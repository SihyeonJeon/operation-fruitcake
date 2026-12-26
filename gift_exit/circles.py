"""The circle rule. A gift never goes to its giver, to anyone who shares a circle with
the giver, or to anyone who saw it opened. This file decides; the model only proposes."""
from .records import key


def refusals(candidate, giver, present):
    """Reasons this person cannot receive the gift. An empty list means they can."""
    who = candidate["name"]
    if candidate["id"] == giver["id"] or key(who) == key(giver["name"]):
        return [f"{who} gave you this."]
    why = []
    if any(candidate["id"] == p["id"] or key(who) == key(p["name"]) for p in present):
        why.append(f"{who} was there when you opened it.")
    theirs = {key(c): c for c in giver["circles"] if c.strip()}
    mine = {key(c) for c in candidate["circles"] if c.strip()}
    for shared in sorted(theirs.keys() & mine):
        why.append(f"{who} and {giver['name']} are both in your {theirs[shared]} circle.")
    if not theirs:
        why.append(f"{giver['name']} has no circle recorded, so nobody can be cleared.")
    elif not mine:
        why.append(f"{who} has no circle recorded, so a link to {giver['name']} can't be ruled out.")
    return why


def sort_out(candidates, giver, present):
    """Splits candidates into (allowed, refused); refused holds (person, reasons)."""
    allowed, refused = [], []
    for person in candidates:
        why = refusals(person, giver, present)
        if why:
            refused.append((person, why))
        else:
            allowed.append(person)
    return allowed, refused
