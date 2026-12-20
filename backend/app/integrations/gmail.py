import json
from datetime import UTC, datetime
from urllib.parse import quote

from app.core.models import Message
from app.database.store import Table
from app.integrations.base import Batch, Client, Item, day_of, label

ORIGIN = "https://gmail.googleapis.com"
BASE = "/gmail/v1/users/me"


class Gmail:
    def __init__(self, http, labels):
        self.http = http
        self.labels = labels

    def fetch(self, credential):
        api = Client(ORIGIN, self.http, credential["access_token"])
        latest = api.json(BASE + "/profile")["historyId"]
        cursor = credential.get("cursor")
        items = []
        keys = set()
        next_cursor = str(latest)
        labels_to_sync = self.labels

        if self.labels == ["INBOX"] and (
            not cursor or cursor.startswith("backfill:")
        ):
            keys, next_cursor = self._inbox_page(
                api, cursor, latest
            )
            labels_to_sync = []

        for academic_label in labels_to_sync:
            incremental = False
            if cursor:
                params = {"startHistoryId": cursor, "labelId": academic_label, "maxResults": 100}
                history, _ = api.request(BASE + "/history", params=params, allow=(404,))
                if history is not None:
                    incremental = True
                    for entry in self._history(api, history, params):
                        for action in ("messagesAdded", "labelsAdded"):
                            keys.update(item["message"]["id"] for item in entry.get(action, []))
            if not incremental:
                keys.update(
                    entry["id"]
                    for entry in api.google_pages(
                        BASE + "/messages", "messages", {"labelIds": academic_label, "maxResults": 100}
                    )
                )
        if len(keys) > 250:
            from app.core.errors import Problem

            raise Problem(502, "gmail_message_limit")
        for key in sorted(keys):
            message = api.json(
                BASE + "/messages/" + quote(key, safe=""), params={"format": "full"}, allow=(404,)
            )
            if message is None or not set(message.get("labelIds", [])) & set(self.labels):
                continue
            payload = message.get("payload", {})
            subject = next(
                (
                    header["value"]
                    for header in payload.get("headers", [])
                    if header["name"].lower() == "subject"
                ),
                None,
            )
            stamp = datetime.fromtimestamp(int(message["internalDate"]) / 1000, UTC)
            items.append(
                Item(
                    Table.MESSAGES,
                    key,
                    Message(
                        title=label(subject, "Academic email"),
                        body=self._body(payload) or message.get("snippet", ""),
                        kind="email",
                        received_at=stamp,
                    ),
                    url="https://mail.google.com/mail/#all/" + quote(key, safe=""),
                    day=day_of(stamp),
                )
            )
        return Batch(items=items, cursor=next_cursor)

    @staticmethod
    def _inbox_page(api, cursor, latest):
        state = (
            json.loads(cursor.removeprefix("backfill:"))
            if cursor else {"history": str(latest)}
        )

        params = {
            "labelIds": "INBOX",
            "maxResults": 50
        }

        if state.get("page"):
            params["pageToken"] = state["page"]

        doc = api.json(BASE + "/messages", params=params)
        keys = {row["id"] for row in doc.get("messages", [])}

        if doc.get("nextPageToken"):
            state["page"] = doc["nextPageToken"]
            next_cursor = "backfill:" + json.dumps(state)
        else:
            next_cursor = state["history"]

        return keys, next_cursor

    @staticmethod
    def _history(api, first, params):
        yield from first.get("history", [])
        if token := first.get("nextPageToken"):
            yield from api.google_pages(BASE + "/history", "history", {**params, "pageToken": token})

    @staticmethod
    def _body(root):
        import base64

        parts = [root]
        plain = []
        while parts and len(plain) < 20:
            part = parts.pop()
            if part.get("filename"):
                continue
            if part.get("mimeType") == "text/plain" and (data := part.get("body", {}).get("data")):
                padding = "=" * (-len(data) % 4)
                plain.append(base64.urlsafe_b64decode(data + padding).decode("utf-8", "replace")[:12000])
            parts.extend(reversed(part.get("parts", [])))
        return "\n".join(plain)[:12000]
