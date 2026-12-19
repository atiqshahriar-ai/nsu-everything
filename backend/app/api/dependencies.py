from typing import Annotated
from uuid import UUID

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials

from app.auth.tokens import bearer, verify_bearer
from app.core.models import Page
from app.database.store import Store


def identity(request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    return verify_bearer(request, credentials)


Actor = Annotated[UUID, Depends(identity)]


def database_scope(request: Request, actor: Actor):
    with request.app.state.db.scope(actor) as store:
        yield store


DB = Annotated[Store, Depends(database_scope, scope="function")]


class Pagination:
    def __init__(
        self,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        offset: Annotated[int, Query(ge=0, le=10000)] = 0,
    ):
        self.limit, self.offset = limit, offset

    @property
    def args(self):
        return self.limit + 1, self.offset

    def page(self, items):
        return Page(
            items=items[: self.limit],
            limit=self.limit,
            offset=self.offset,
            next_offset=self.offset + self.limit if len(items) > self.limit else None,
        )


Paging = Annotated[Pagination, Depends()]
