from contextlib import contextmanager
from enum import StrEnum
from uuid import UUID

from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app.core.errors import Problem


class Table(StrEnum):
    MESSAGES = "messages"
    MATERIALS = "materials"
    ASSESSMENTS = "assessments"
    RESULTS = "results"
    ATTENDANCE = "attendance_sessions"
    SUMMARIES = "attendance_summaries"
    HISTORY = "history"
    HISTORY_OVERVIEWS = "history_overviews"
    COURSE_GRADES = "course_grades"
    EVENTS = "events"
    TASKS = "tasks"
    CANDIDATES = "candidates"
    NOTIFICATIONS = "notifications"


class Database:
    def __init__(self, dsn, *, minimum=0, maximum=8):
        self.pool = (
            ConnectionPool(
                dsn,
                min_size=minimum,
                max_size=maximum,
                timeout=4,
                kwargs={"row_factory": dict_row, "prepare_threshold": None},
                open=False,
            )
            if dsn
            else None
        )

    def open(self):
        if self.pool:
            self.pool.open()

    def close(self):
        if self.pool:
            self.pool.close()

    @contextmanager
    def scope(self, owner: UUID):
        with self._transaction() as conn:
            conn.execute("SET LOCAL ROLE nsu_app")
            conn.execute("SELECT set_config('nsu.actor', %s, true)", (str(owner),))
            yield Store(conn, owner)

    @contextmanager
    def dispatch(self):
        with self._transaction() as conn:
            conn.execute("SET LOCAL ROLE nsu_dispatch")
            yield conn

    @contextmanager
    def _transaction(self):
        if self.pool is None:
            raise Problem(503, "database_unavailable")
        with self.pool.connection() as conn, conn.transaction():
            conn.execute("SET LOCAL statement_timeout = '8s'")
            conn.execute("SET LOCAL lock_timeout = '4s'")
            yield conn


class Store:
    def __init__(self, conn, owner):
        self.conn = conn
        self.owner = owner

    def all(self, query, args=()):
        return self.conn.execute(query, args).fetchall()

    def one(self, query, args=(), *, required=False):
        item = self.conn.execute(query, args).fetchone()
        if item is None and required:
            raise Problem(404, "record_not_found")
        return item

    def run(self, query, args=()):
        return self.conn.execute(query, args).rowcount

    def profile(self, lock=False):
        suffix = " FOR UPDATE" if lock else ""
        row = self.one("SELECT * FROM nsu.profiles WHERE owner_id=%s" + suffix, (self.owner,))
        if row is None:
            raise Problem(409, "onboarding_required")
        return row

    def course(self, course_id, lock=False):
        suffix = " FOR UPDATE" if lock else ""
        return self.one(
            "SELECT * FROM nsu.courses WHERE owner_id=%s AND id=%s" + suffix,
            (self.owner, course_id),
            required=True,
        )

    def audit(self, action, target=None):
        self.run(
            "INSERT INTO nsu.audit (owner_id,action,target) VALUES (%s,%s,%s)", (self.owner, action, target)
        )

    def record(self, table: Table, record_id, *, lock=False):
        suffix = sql.SQL(" FOR UPDATE OF t") if lock else sql.SQL("")
        return self.one(
            self._select(table) + sql.SQL(" WHERE t.owner_id=%s AND t.id=%s") + suffix,
            (self.owner, record_id),
            required=True,
        )

    def records(self, table: Table, *, filters=(), params=(), limit=50, offset=0, recent=False):
        condition = sql.SQL("").join(sql.SQL(" AND ") + sql.SQL(clause) for clause in filters)
        order = "t.occurred_on DESC NULLS LAST,t.id" if recent else "t.occurred_on NULLS LAST,t.id"
        if table is Table.EVENTS and not recent:
            order = "t.occurred_on NULLS LAST,(t.data->>'starts_at')::timestamptz NULLS FIRST,t.id"

        return self.all(
            self._select(table)
            + sql.SQL(" WHERE t.owner_id=%s")
            + condition
            + sql.SQL(" ORDER BY " + order + " LIMIT %s OFFSET %s"),
            (self.owner, *params, limit, offset),
        )

    @staticmethod
    def _select(table: Table):
        return sql.SQL("""SELECT t.*,c.provider,c.last_success,c.state AS connection_state,
            coalesce(c.state IN ('expired','blocked','failed','disconnected') OR c.error_code IS NOT NULL OR
            c.last_success < now() - (2 * c.interval_minutes * interval '1 min'),false) AS stale
            FROM nsu.{} t LEFT JOIN nsu.connections c
            ON (t.owner_id,t.connection_id)=(c.owner_id,c.id)""").format(sql.Identifier(table.value))

    def save(
        self,
        table: Table,
        data,
        *,
        course_id=None,
        occurred_on=None,
        source="manual",
        connection_id=None,
        source_id=None,
        source_url=None,
        **links,
    ):
        columns = [
            "owner_id",
            "course_id",
            "occurred_on",
            "source",
            "connection_id",
            "source_id",
            "source_url",
            "data",
            *links,
        ]
        values = (
            self.owner,
            course_id,
            occurred_on,
            source,
            connection_id,
            source_id,
            source_url,
            Jsonb(data),
            *links.values(),
        )
        conflict = sql.SQL("")
        if connection_id and source_id:
            course_update = (
                "coalesce(excluded.course_id,nsu.messages.course_id)"
                if table is Table.MESSAGES
                else "excluded.course_id"
            )
            conflict = sql.SQL("""ON CONFLICT (owner_id,connection_id,source_id)
                DO UPDATE SET course_id={},occurred_on=excluded.occurred_on,
                source=excluded.source,source_url=excluded.source_url,data=excluded.data,updated_at=now()""").format(
                sql.SQL(course_update)
            )
        return self.one(
            sql.SQL("INSERT INTO nsu.{} ({}) VALUES ({}) {} RETURNING *").format(
                sql.Identifier(table.value),
                sql.SQL(",").join(map(sql.Identifier, columns)),
                sql.SQL(",").join(sql.Placeholder() for _ in values),
                conflict,
            ),
            values,
        )

    def change(self, table: Table, record_id, data, occurred_on=None, *, course_id=None):
        return self.one(
            sql.SQL("""UPDATE nsu.{} SET data=%s,occurred_on=%s,course_id=%s,updated_at=now()
                WHERE owner_id=%s AND id=%s RETURNING *""").format(sql.Identifier(table.value)),
            (Jsonb(data), occurred_on, course_id, self.owner, record_id),
            required=True,
        )

    def remove(self, table: Table, record_id):
        self.run(
            sql.SQL("DELETE FROM nsu.{} WHERE owner_id=%s AND id=%s").format(sql.Identifier(table.value)),
            (self.owner, record_id),
        )
