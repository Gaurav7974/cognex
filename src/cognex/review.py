"""Consume a local approval in the same transaction as its write."""

from dataclasses import dataclass
from sqlite3 import Connection


@dataclass(frozen=True)
class Approval:
    review_id: str
    payload: str

    def consume(self, conn: Connection) -> None:
        deleted = conn.execute(
            "DELETE FROM pending_writes WHERE id=? AND payload=?",
            (self.review_id, self.payload),
        )
        if deleted.rowcount != 1:
            raise ValueError("Review is missing, changed or already applied")
