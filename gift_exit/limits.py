"""What the public page may use in a day. Counts live in the ledger's file, so a sleep or a reset
doesn't start them over."""
from . import config
from .gateway import GatewayError

NAMES = {"note": "notes", "photo": "photos and papers", "memo": "voice memos", "model": "calls to the model"}


def full(kind, limit):
    return f"This page takes {limit} {NAMES[kind]} a day, and today's are used up. The count starts again at midnight UTC."


class LimitReached(GatewayError):
    """The message is written for the owner."""


class Limits:
    def __init__(self, records, limits=None):
        self.records, self.limits = records, limits or config.DAY_LIMITS

    def take(self, kind):
        if not self.records.take(kind, self.limits[kind]):
            raise LimitReached(full(kind, self.limits[kind]))

    def today(self):
        return {kind: {"name": NAMES[kind], "used": self.records.used(kind), "limit": limit}
                for kind, limit in self.limits.items()}
