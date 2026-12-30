"""The state of the ledger as plain data. The page and /state.json both read this."""
import datetime as dt

from . import config, rules
from .records import DECIDED


def day(text):
    """2027-03-25 as 25 March 2027. Takes a full timestamp too."""
    found = dt.date.fromisoformat(text[:10])
    return f"{found.day} {found:%B %Y}"


def _person(agent, id, names):
    return {"id": id, "name": names.get(id, "")} if id else None


def _refund(row, way_back):
    """Where the store's page sends the money for a gift still in custody: to the giver who is then told, to the giver,
    to you, or the page is silent. None when the gift is settled or no store page was read."""
    b = way_back
    if row["state"] in DECIDED or not b or not b.get("store") or not b.get("read"):
        return None
    if any(r["tells"] for r in b["loud"]):
        return "giver told"
    if b["loud"]:
        return "giver"
    return "you" if b["quiet"] else "silent"


def gift(agent, row, names, full=False):
    way_back = agent.records.latest(row["id"], "store")
    out = {
        "id": row["id"], "item": row["item"], "giver": _person(agent, row["giver_id"], names), "store": row["store"],
        "received": row["received"], "bought": row["bought"], "present": [_person(agent, i, names) for i in row["present"]], "said": row["said"],
        "state": row["state"], "open": row["state"] not in DECIDED,
        "last_day": {"day": row["last_day"], "from": row["last_day_from"]} if row["last_day"] else None,
        "planned": {"person": _person(agent, row["planned_for"], names), "day": row["planned_day"]} if row["planned_for"] else None,
        "passed_to": _person(agent, row["passed_to"], names),
        "wake": agent.records.one("select at,why from wakes where gift_id=? and done is null", row["id"]),
        "refund": _refund(row, way_back),
    }
    if full:
        out["way_back"] = way_back
        out["way_on"] = agent.records.latest(row["id"], "people")
        out["thank_you"] = agent.records.latest(row["id"], "thank-you")
        out["files"] = agent.records.rows("select id,kind,name,place,added from files where gift_id=?", row["id"])
        out["history"] = [h for h in agent.records.history(row["id"]) if h["kind"] not in ("store", "people")]
    return out


def sentences(agent):
    """Every store sentence on show, once per gift, with the page it stands in."""
    out = []
    for row in agent.records.gifts():
        found = agent.records.latest(row["id"], "store") or {}
        seen = set()
        for c in found.get("claims", []):
            if c["sentence"] and (c["sha256"], c["sentence"]) not in seen:
                seen.add((c["sha256"], c["sentence"]))
                out.append({"gift": row["id"], "store": found["store"], **{k: c[k] for k in ("sha256", "fetched", "url", "sentence")}})
        for sentence in (found.get("earlier") or {}).get("sentences", []):
            out.append({"gift": row["id"], "store": found["store"], "sha256": "earlier-capture", "fetched": found["earlier"]["captured"],
                        "url": found["earlier"]["url"], "sentence": sentence})
    return out


def on_show(agent, digest, sentence):
    return any(s["sha256"] == digest and s["sentence"] == sentence for s in sentences(agent))


def state(agent, full=False):
    people = agent.records.people()
    names = {p["id"]: p["name"] for p in people}
    granted = agent.gateway.connections()
    return {
        "product": config.name(),
        "gifts": [gift(agent, g, names, full) for g in agent.records.gifts()],
        "people": [{**p, "next_occasion": agent.next_occasion(p)} for p in people],
        "journal": agent.records.rows("select at,gift_id,text from journal order by id desc limit 50"),
        "wakes": agent.waker.pending(),
        "limits": agent.limits.today(),
        "stores": sorted(rules.STORES),
        "connected": {"pinecone": "pinecone" in granted, "model": agent.model.name if agent.model.ready() else None, "model_on_sprite": agent.model.on_sprite(),
                      "deepgram": "deepgram" in granted, "box": "box" in granted},
    }
