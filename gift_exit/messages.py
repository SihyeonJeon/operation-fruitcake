"""What the service says after an action. The text travels in the page's address, where anyone can write, so a page shows it
only when it is one the service makes: a confirmation of what the records hold now, or a refusal. Each text belongs to one of
these two outcomes, and that decides how it looks."""
from collections import deque
from typing import NamedTuple

from . import config
from .agent import REFUSALS
from .limits import full
from .records import DECIDED
from .view import day

KEPT, RESET, MORE = "Kept with the gift.", "The invented household is back as it was.", "Added. There is more in this photo."
OPENED, CHECKED = "Case opened.", "The store's pages are checked again."
OFF = " The pin is off the sweater."
UNSCHEDULED = "Saved, but the wake-up could not be scheduled: "
LONGEST = 400

given = deque(maxlen=100)  # the last refusals of this process, for the ones that quote another program


class Message(NamedTuple):
    text: str
    done: bool


def opened(n):
    return OPENED if n == 1 else f"{n} cases opened."


def saved(name):
    return f"Saved: {name}."


def last_day(gift):
    return f'Last day set to {day(gift["last_day"])}.'


def planned(gift, name):
    return f'Planned for {name} on {day(gift["planned_day"])}.'


def decided(gift, name=""):
    return (f"Marked as given to {name}." if gift["state"] == "passed on" else f'Marked as {gift["state"]}.') + OFF


def _done(agent, place, gift):
    """The confirmations that are true on this page now."""
    if place == "home":
        yield RESET
        for n in range(2, len(agent.records.gifts()) + 1):
            yield opened(n)
    elif place == "people":
        for p in agent.records.people():
            yield saved(p["name"])
    elif place == "photo":
        yield MORE
    elif gift:
        name = lambda id: agent.records.person(id)["name"]
        yield from (OPENED, CHECKED, KEPT)
        if gift["last_day"] and gift["last_day_from"] == "you":
            yield last_day(gift)
        if gift["state"] == "planned":
            yield planned(gift, name(gift["planned_for"]))
        if gift["state"] in DECIDED:
            yield decided(gift, name(gift["passed_to"]) if gift["passed_to"] else "")


def _refused(agent, gift):
    yield from REFUSALS.values()
    for kind, limit in agent.limits.limits.items():
        yield full(kind, limit)
    if gift:
        for p in agent.records.people():
            yield f'Pick a day from today on. {p["name"]} has no occasion recorded.'
            yield " ".join(agent.refusals(gift, p))
    yield from tuple(given)


def remember(text):
    if text not in given:
        given.append(text)


def known(agent, text, place, gift=None):
    """The message in an address, or None when the service wouldn't say it here."""
    if text:
        for done, texts in ((True, _done(agent, place, gift)), (False, _refused(agent, gift))):
            if any(text == t[:LONGEST] for t in texts):
                return Message(text, done)
    return None
