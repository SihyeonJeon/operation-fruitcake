"""The state of the ledger as plain data. The page and /state.json both read this."""
from . import config, rules
from .records import DECIDED


def _person(agent, id, names):
    return {"id": id, "name": names.get(id, "")} if id else None


def gift(agent, row, names, full=False):
    out = {
        "id": row["id"], "item": row["item"], "giver": _person(agent, row["giver_id"], names), "store": row["store"],
        "received": row["received"], "present": [_person(agent, i, names) for i in row["present"]], "said": row["said"],
        "state": row["state"], "open": row["state"] not in DECIDED,
        "last_day": {"day": row["last_day"], "from": row["last_day_from"]} if row["last_day"] else None,
        "planned": {"person": _person(agent, row["planned_for"], names), "day": row["planned_day"]} if row["planned_for"] else None,
        "passed_to": _person(agent, row["passed_to"], names),
        "wake": agent.records.one("select at,why from wakes where gift_id=? and done is null", row["id"]),
    }
    if full:
        out["way_back"] = agent.records.latest(row["id"], "store")
        out["way_on"] = agent.records.latest(row["id"], "people")
        out["thank_you"] = agent.records.latest(row["id"], "thank-you")
        out["files"] = agent.records.rows("select id,kind,name,place,added from files where gift_id=?", row["id"])
        out["history"] = [h for h in agent.records.history(row["id"]) if h["kind"] not in ("store", "people")]
    return out


def state(agent, full=False):
    people = agent.records.people()
    names = {p["id"]: p["name"] for p in people}
    granted = agent.gateway.connections()
    return {
        "product": config.PRODUCT_NAME,
        "gifts": [gift(agent, g, names, full) for g in agent.records.gifts()],
        "people": [{**p, "next_occasion": agent.next_occasion(p)} for p in people],
        "journal": agent.records.rows("select at,gift_id,text from journal order by id desc limit 50"),
        "wakes": agent.waker.pending(),
        "stores": sorted(rules.STORES),
        "connected": {"pinecone": "pinecone" in granted, "model": agent.model.name if agent.model.ready() else None,
                      "deepgram": "deepgram" in granted, "box": "box" in granted},
    }
