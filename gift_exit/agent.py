"""What the agent does with a gift: read the note, work out a way out, propose people, draft
the thank-you, set the wake-up. The model and the partners propose; rules.py and circles.py decide."""
import datetime as dt
import json
import re

from . import circles, config, rules, tasks, wake
from .gateway import Busy, Gateway, GatewayError
from .limits import LimitReached, Limits
from .pages import Library
from .partners import DiskFiles, Ears, MergedMemory, Model, files_for, in_context, sentence_id
from .records import DECIDED, Records, key, now, stamp


# What the service refuses with. The refusals that name a person or an error are worded where they are raised.
REFUSALS = {
    "empty note": "There is nothing in the note yet.",
    "note needs model": "Reading a note in your own words needs the model connector, and none is connected yet. The form below takes the same facts one by one.",
    "photo needs model": "A photo can't be read yet, because no model is connected. The form takes the same facts one by one.",
    "kind of picture": "That kind of picture can't be read. JPEG, PNG, WebP and HEIC can.",
    "local kind of picture": "This photo format can't be read here. Send a JPEG or PNG.",
    "model busy": Busy.TEXT,
    "nothing in photo": "No present could be made out in that photo. The form takes the same facts one by one.",
    "not waiting": "That present isn't waiting to be added.",
    "half a gift": "It needs a name for the present and the person who gave it.",
    "no gift in note": "The note names no gift together with the person who gave it.",
    "ledger full": "The ledger is full. Put it back to the start to make room.",
    "memo needs ears": "Listening to a voice memo needs the Deepgram connector, which isn't connected yet.",
    "memo needs model": "Reading what a memo says needs the model connector, and none is connected yet.",
    "shelf full": "The file shelf is full.",
    "no such gift": "There is no such gift.",
    "nameless": "A person needs a name.",
    "no date": "That date can't be read.",
    "draft needs model": "Drafting the note needs the model connector, and none is connected yet.",
    "no such person": "There is no such person.",
    "not a choice": "That isn't one of the choices.",
    "not sound": "That isn't a sound file.",
    "no photo": "There is no photo in that form.",
    "no address": "There is nothing at this address.",
    "not a file": "That isn't a photo or a PDF.",
    "large file": f"That is too large; the limit is {config.MAX_UPLOAD // 1000} KB.",
    "large form": f"That is too large; the limit is {config.MAX_FORM // 1000} KB.",
    "no answer": "A connected service did not answer. Try once more in a minute.",
    **{state: f"This gift is already {state}." for state in DECIDED},
}


class Refused(Exception):
    """The agent will not do this; the message says why in words the owner can read."""


class Agent:
    def __init__(self, records=None, gateway=None, library=None, model=None, memory=None, ears=None, waker=None,
                 disk=None):
        self.records = records or Records()
        self.gateway = gateway or Gateway()
        self.library = library or Library(self.records)
        self.limits = Limits(self.records)
        self.model = model or Model(self.gateway, limits=self.limits, records=self.records)
        self.memory = memory or MergedMemory(self.gateway, count=config.DATA / "reranked.json")
        self.ears = ears or Ears(self.gateway)
        self.waker = waker or wake.Waker(self.records)
        self.disk = disk or DiskFiles()
        self.waiting = DiskFiles("read")  # photos that were read and whose present isn't in the ledger yet
        self.stored = set()

    # intake
    def read_note(self, note, heard=False):
        """A note in the owner's words becomes gifts and people. A memo was counted when it was heard."""
        note = note.strip()
        if not note:
            raise Refused(REFUSALS["empty note"])
        if not self.model.ready():
            raise Refused(REFUSALS["note needs model"])
        if not heard:
            self.limits.take("note")
        people = self.records.people()
        if self.model.on_sprite():
            names = [p["name"] for p in people]
            return self.file(from_copied(self.model.ask(tasks.READ_NOTE, {"note": note, "known": names}), names))
        known = [{"name": p["name"], "circles": p["circles"]} for p in people]
        return self.file(self.model.ask(tasks.READ_NOTE, {"note": note, "today": now().date().isoformat(), "known": known}))

    def read_photo(self, picture, content_type, name, note=""):
        """A photo of a present or of its gift receipt becomes a draft for the owner to correct. Nothing is in
        the ledger until `add_from_photo`. Returns the draft's ID."""
        if not self.model.ready():
            raise Refused(REFUSALS["photo needs model"])
        if content_type not in self.model.PICTURES:
            raise Refused(REFUSALS["kind of picture"])
        if self.model.on_sprite() and content_type not in self.model.LOCAL_PICTURES:
            raise Refused(REFUSALS["local kind of picture"])
        self._room(1)
        self._shelf_room()
        self.limits.take("photo")
        here = self.model.on_sprite()
        found = self.model.ask(tasks.READ_PHOTO, {"note": note} if here else {"today": now().date().isoformat(), "note": note},
                               (content_type, picture))
        listed = found.get("gifts") if isinstance(found.get("gifts"), list) else []
        items = [{"item": _words(g["item"]), "store": rules.store_named(_words(g.get("store"))) or _words(g.get("store")),
                  "bought": _past(g.get("bought")) or ""} for g in listed if isinstance(g, dict) and _words(g.get("item"))]
        if here:  # it has named a store and a day the picture doesn't show, and one present twice
            first = {}
            for i in items:
                first.setdefault(key(i["item"]), {"item": i["item"], "store": "", "bought": ""})
            items = list(first.values())
        if not items:
            raise Refused(REFUSALS["nothing in photo"])
        for old in self.records.rows("select id from drafts where at < ?", stamp(now() - dt.timedelta(days=1))):
            self._drop_draft(old["id"])
        id = self.waiting.put(name, picture, content_type)
        with self.records.write() as db:
            db.execute("insert into drafts values(?,?,?,?,?,?)", (id, stamp(), name[:120], content_type, note, json.dumps(items)))
        return id

    def draft(self, id):
        """What a photo was read as: {id, name, note, items}. An item that is in the ledger by now is None."""
        row = self.records.one("select * from drafts where id=?", id)
        return {**row, "items": json.loads(row["items"])} if row else None

    def add_from_photo(self, id, n, person, gift):
        """The owner has checked the fields, so the present goes into the ledger with its photo."""
        draft = self.draft(id)
        if not draft or not 0 <= n < len(draft["items"]) or not draft["items"][n]:
            raise Refused(REFUSALS["not waiting"])
        if not _words(gift.get("item")) or not _words(gift.get("giver")):
            raise Refused(REFUSALS["half a gift"])
        self._room(1, 1)
        self._shelf_room()
        kept = self._put(draft["name"], self.waiting.get(id), draft["type"])
        ids = self.file({"people": [person], "gifts": [gift]})
        self._shelve(ids[0], "photo", draft["name"], *kept)
        draft["items"][n] = None
        if any(draft["items"]):
            with self.records.write() as db:
                db.execute("update drafts set items=? where id=?", (json.dumps(draft["items"]), id))
        else:
            self._drop_draft(id)
        return ids

    def _drop_draft(self, id):
        with self.records.write() as db:
            db.execute("delete from drafts where id=?", (id,))
        self.waiting.drop(id)

    def file(self, found):
        people = [p for p in found.get("people") or [] if isinstance(p, dict) and _words(p.get("name"))]
        gifts = [g for g in found.get("gifts") or [] if isinstance(g, dict) and _words(g.get("item")) and _words(g.get("giver"))]
        if not gifts:
            raise Refused(REFUSALS["no gift in note"])
        things = {key(_words(g["item"])) for g in gifts}  # a model sometimes lists the present itself as a person
        people = [p for p in people if key(_words(p["name"])) not in things]
        self._room(len(gifts), len(people))
        for p in people:
            self.records.save_person(_words(p["name"]), _list(p.get("circles")), _words(p.get("likes")),
                                     [{"name": _words(o.get("name"), 60) or "occasion", "date": _day(o["date"])}
                                      for o in p.get("occasions") or [] if isinstance(o, dict) and _day(o.get("date"))])
        ids = []
        for g in gifts:
            giver = self.records.save_person(_words(g["giver"]))
            present = [self.records.save_person(n) for n in _list(g.get("present")) if key(n) not in things]
            store = _words(g.get("store"))
            ids.append(self.records.add_gift(_words(g["item"]), giver, rules.store_named(store) or store,
                                             _day(g.get("received")), present, _words(g.get("said")), _past(g.get("bought"))))
            self.records.note(ids[-1], "added", {"giver": _words(g["giver"])})
        return ids

    def _room(self, gifts, people=0):
        if len(self.records.gifts()) + gifts > config.MAX_GIFTS or len(self.records.people()) + people > config.MAX_PEOPLE:
            raise Refused(REFUSALS["ledger full"])

    def hear(self, audio, content_type):
        if not self.ears.ready():
            raise Refused(REFUSALS["memo needs ears"])
        if not self.model.ready():
            raise Refused(REFUSALS["memo needs model"])
        self.limits.take("memo")
        return self.ears.hear(audio, content_type)

    def keep_file(self, gift_id, kind, name, body, content_type):
        self._gift(gift_id)
        self.limits.take("photo")
        self._keep(gift_id, kind, name, body, content_type)

    def _keep(self, gift_id, kind, name, body, content_type):
        self._shelf_room()
        self._shelve(gift_id, kind, name, *self._put(name, body, content_type))

    def _shelf_room(self):
        if len(self.records.rows("select id from files")) >= config.MAX_FILES:
            raise Refused(REFUSALS["shelf full"])

    def _put(self, name, body, content_type):
        shelf = files_for(self.gateway)
        shelf = self.disk if shelf.place == "disk" else shelf
        return shelf.place, shelf.put(name, body, content_type)

    def _shelve(self, gift_id, kind, name, place, ref):
        with self.records.write() as db:
            db.execute("insert into files(gift_id,kind,name,place,ref,added) values(?,?,?,?,?,?)",
                       (gift_id, kind, name[:120], place, ref, stamp()))

    def _gift(self, id, open_only=False):
        gift = self.records.gift(id)
        if not gift:
            raise Refused(REFUSALS["no such gift"])
        if open_only and gift["state"] in DECIDED:
            raise Refused(REFUSALS[gift["state"]])
        return gift

    # the way back to the store
    def read_store(self, store, item="", received=None, bought=None):
        """Every statement about a store, each with the sentence it stands on."""
        pages, unread = [], []
        for url in rules.STORES.get(store, []):
            page = self.library.get(store, url)
            if page and len(page.sentences) >= 20:
                pages.append(page)
            else:
                unread.append({"url": url, "why": self.library.why_not(url) or "The page came back without its text."})
        reader, claims, limited = "word patterns", None, ""
        if pages and self.model.takes(tasks.READ_STORE):
            try:
                claims = self._ask_about(pages, item)
                reader = self.model.name
            except LimitReached as full:
                limited = str(full)
            except (GatewayError, KeyError, ValueError, TypeError):
                pass
        if claims is None:
            claims = rules.read_by_pattern(pages)
        claims = rules.check(claims, pages)
        everything = list(claims)
        claims, best, aside = rules.settle(claims, item, store, received or now().date(), bought,
                                           chosen_by="" if reader == "word patterns" else reader)
        quiet, loud = rules.routes(claims)
        answer = {"store": store, "read": bool(pages), "reader": reader, "claims": rules.as_dicts(claims) if pages else [], "quiet": quiet,
                  "loud": loud, "limited": limited, "other_goods": [c.why for c in aside],
                  "last_day": {"day": best["day"].isoformat(), "how": best["how"], **{k: getattr(best["claim"], k) for k in (
                      "sentence", "url", "fetched", "sha256", "why")}} if best else None, "unread": unread, "earlier": None if pages else rules.CAPTURES.get(store),
                  "accounts": [a for a in rules.ACCOUNTS["returns"] if a["store"] == store]}
        if pages:
            answer["index_problem"] = self.remember_store(store, everything)
        return answer

    def _ask_about(self, pages, item):
        text = [{"url": p.url, "text": "\n".join(
            s.text for s in p.sentences if rules.re.search("gift|return|refund|exchang", s.heading + s.text, rules.re.I))[:60000]}
            for p in pages]
        found = self.model.ask(tasks.READ_STORE, {"item": item, "pages": text})
        return [rules.Claim(str(c.get("topic")), _words(c.get("statement"), 400), str(c.get("sentence") or ""))
                for c in found["claims"] if isinstance(c, dict)]

    def remember_store(self, store, claims):
        rows = {}
        for c in claims:
            if c.sentence:
                rows[sentence_id(store, c.sentence)] = {
                    "chunk_text": in_context(store, c.topic, c.sentence),
                    "store": store, "topic": c.topic, "sentence": c.sentence, "url": c.url, "fetched": c.fetched, "sha256": c.sha256}
        fresh = [{"_id": id, **row} for id, row in rows.items() if (id, row["fetched"]) not in self.stored]
        try:
            if fresh:
                self.memory.put("stores", fresh)
                self.stored |= {(row["_id"], row["fetched"]) for row in fresh}
        except GatewayError as error:
            return str(error)
        return ""

    def ask_stores(self, question, top=3):
        """The stores' sentences nearest a question. Each hit is looked up again in the saved page. A sentence a
        store has since taken off its page fails that, so more are asked for than are shown."""
        hits = []
        for hit in self.memory.search("stores", question, top * 4):
            page = self.library.saved(hit["url"])
            if page and page.find(hit["sentence"]):
                hits.append({**hit, "fetched": page.fetched, "sha256": page.sha256})
        return hits[:top]

    # someone who would like it
    def propose(self, gift):
        """People the gift could go to and the ones the circle rule refused, with reasons."""
        everyone = self.records.people()
        giver = self.records.person(gift["giver_id"])
        present = [p for p in everyone if p["id"] in gift["present"]]
        ranked, how = self._ranked(gift, everyone)
        allowed, refused = circles.sort_out([p for p, _ in ranked], giver, present)
        scores = {p["id"]: why for p, why in ranked}
        return {
            "how": how,
            "people": [{"id": p["id"], "name": p["name"], "likes": p["likes"], "why": scores[p["id"]],
                        "occasion": self.next_occasion(p)} for p in allowed[:3]],
            "refused": [{"id": p["id"], "name": p["name"], "why": why} for p, why in refused],
            "reminders": rules.ACCOUNTS["regifts"]}

    def _ranked(self, gift, everyone):
        by_id = {p["id"]: p for p in everyone}
        by_name = {key(p["name"]): p for p in everyone}
        if self.model.takes(tasks.PROPOSE):
            try:
                found = self.model.ask(tasks.PROPOSE, {"gift": gift["item"], "people": [
                    {"name": p["name"], "likes": p["likes"], "occasions": p["occasions"]} for p in everyone],
                    "today": now().date().isoformat()})
                return ([(by_name[key(str(p["name"]))], _words(p.get("why"), 300)) for p in found["people"]
                         if isinstance(p, dict) and key(str(p.get("name"))) in by_name], self.model.name)
            except (GatewayError, KeyError, ValueError, TypeError):
                pass
        try:
            hits = self.memory.search("people", f"Would enjoy: {gift['item']}", 8)
            ranked = [(by_id[int(h["person"])], f"match {h['score']:.2f}") for h in hits if int(h["person"]) in by_id]
            if ranked:
                return ranked, "Pinecone, gift against what each person likes"
        except (GatewayError, KeyError, ValueError):
            pass
        return [(p, "") for p in everyone if p["likes"]], "everyone with a like on record, in ledger order"

    @staticmethod
    def next_occasion(person, today=None):
        today = today or now().date()
        ahead = []
        for o in person["occasions"]:
            day = dt.date.fromisoformat(o["date"])
            while day < today:
                try:
                    day = day.replace(year=day.year + 1)
                except ValueError:
                    day = dt.date(day.year + 1, 3, 1)
            ahead.append((day.isoformat(), o["name"]))
        return dict(zip(("date", "name"), min(ahead))) if ahead else None

    def add_person(self, name, person_circles, likes, occasion="", day=""):
        if not _words(name):
            raise Refused(REFUSALS["nameless"])
        self._room(0, 1)
        id = self.records.save_person(_words(name, 60), _list(person_circles), _words(likes),
                                      [{"name": _words(occasion, 60), "date": _day(day)}] if _words(occasion) and _day(day) else [])
        try:
            self.remember_people()
        except GatewayError:
            pass  # the people stay in the ledger; the next save sends them again
        return id

    def remember_people(self):
        rows = [{"_id": f"person-{p['id']}", "chunk_text": p["likes"], "person": str(p["id"])}
                for p in self.records.people() if p["likes"]]
        if rows:
            self.memory.put("people", rows)

    # everything for one gift
    def work_out(self, gift_id):
        gift = self._gift(gift_id, open_only=True)
        received = dt.date.fromisoformat(gift["received"])
        store = rules.store_named(gift["store"])
        if store:
            answer = self.read_store(store, gift["item"], received, dt.date.fromisoformat(gift["bought"]) if gift["bought"] else None)
            if gift["last_day_from"] != "you":
                best = answer["last_day"]
                self.records.set_gift(gift_id, last_day=best["day"] if best else None, last_day_from="store" if best else None)
        else:
            answer = {"store": gift["store"], "read": False, "claims": [], "quiet": [], "loud": [], "unread": [],
                      "earlier": None, "accounts": [], "reader": ""}
        self.records.note(gift_id, "store", answer)
        self.records.note(gift_id, "people", self.propose(gift))
        self.thank(gift_id, quietly=True)
        return self.watch(gift_id)

    def watch(self, gift_id):
        """One wake-up before the last day, while the gift is undecided."""
        gift = self.records.gift(gift_id)
        if gift["state"] == "undecided" and gift["last_day"]:
            last = dt.date.fromisoformat(gift["last_day"])
            found = (self.records.latest(gift_id, "store") or {}).get("last_day")
            says = f" The store's page: \"{found['sentence']}\"" if found and gift["last_day_from"] == "store" else ""
            return self.waker.set(gift_id, wake.before(last), f"The {gift['item']}: the last day to take it back is "
                                  f"{gift['last_day']}, and it is still undecided.{says}")
        if gift["state"] != "planned":
            return self.waker.clear(gift_id)
        return ""

    def set_last_day(self, gift_id, day):
        self._gift(gift_id, open_only=True)
        if not _day(day):
            raise Refused(REFUSALS["no date"])
        self.records.set_gift(gift_id, last_day=_day(day), last_day_from="you")
        self.records.note(gift_id, "last day", {"day": _day(day)})
        return self.watch(gift_id)

    def thank(self, gift_id, said=None, quietly=False):
        gift = self._gift(gift_id)
        if said:
            self.records.set_gift(gift_id, said=said[:600])
            gift["said"] = said[:600]
        if not self.model.takes(tasks.THANK, unasked=quietly):
            if quietly:
                return None
            raise Refused(REFUSALS["draft needs model"])
        giver = self.records.person(gift["giver_id"])
        try:
            note = _words(self.model.ask(tasks.THANK, {"gift": gift["item"], "giver": giver["name"],
                                                       "known_through": giver["circles"],
                                                       # the model on the Sprite mixes up who made a remark, so it gets none
                                                       "said": "" if self.model.on_sprite() else gift["said"]}, fresh=not quietly).get("note"), 1500)
        except (GatewayError, KeyError, ValueError, TypeError) as error:
            if quietly:
                return None
            if isinstance(error, (LimitReached, Busy)):
                raise
            raise Refused(f"The note could not be drafted: {error}") from None
        self.records.note(gift_id, "thank-you", {"note": note})
        return note

    # the owner decides
    def refusals(self, gift, person):
        return circles.refusals(person, self.records.person(gift["giver_id"]),
                                [self.records.person(i) for i in gift["present"]])

    def plan(self, gift_id, person_id, day=None):
        """The owner picks a person and an occasion; the Sprite wakes on that day."""
        gift, person = self._gift(gift_id, open_only=True), self.records.person(person_id)
        if not person:
            raise Refused(REFUSALS["no such person"])
        why = self.refusals(gift, person)
        if why:
            self.records.note(gift_id, "refused", {"person": person["name"], "why": why})
            raise Refused(" ".join(why))
        occasion = self.next_occasion(person)
        day = _day(day) or (occasion or {}).get("date")
        if not day or day < now().date().isoformat():
            raise Refused(f"Pick a day from today on. {person['name']} has no occasion recorded.")
        self.records.set_gift(gift_id, state="planned", planned_for=person_id, planned_day=day)
        self.records.note(gift_id, "planned", {"person": person["name"], "day": day})
        name = f" ({occasion['name']})" if occasion and occasion["date"] == day else ""
        at = wake.at_day(dt.date.fromisoformat(day))
        if at <= now():
            at = now() + dt.timedelta(minutes=2)
        return self.waker.set(gift_id, at, f"Today{name} the {gift['item']} goes to {person['name']}. "
                              "Take out tags, gift receipt, cards and any registry number, and wrap it again.")

    def give(self, gift_id, person_id, already=False):
        """Records that the gift went to someone. The circle rule runs here too."""
        gift, person = self._gift(gift_id, open_only=True), self.records.person(person_id)
        if not person:
            raise Refused(REFUSALS["no such person"])
        why = self.refusals(gift, person)
        if why and not already:
            self.records.note(gift_id, "refused", {"person": person["name"], "why": why})
            raise Refused(" ".join(why))
        self.records.set_gift(gift_id, passed_to=person_id)
        return self.decide(gift_id, "passed on", {"to": person["name"], "against_the_rule": why})

    def decide(self, gift_id, state, more=None):
        self._gift(gift_id, open_only=True)
        if state not in DECIDED:
            raise Refused(REFUSALS["not a choice"])
        self.records.set_gift(gift_id, state=state)
        self.records.note(gift_id, "decided", {"state": state, **(more or {})})
        return self.waker.clear(gift_id)


def _words(value, limit=160):
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def _list(value):
    value = value if isinstance(value, list) else [value]
    return [w for w in (_words(v, 60) for v in value) if w][:12]


KIN = {"aunt", "auntie", "uncle", "cousin", "grandma", "grandpa", "granny", "gran", "nana", "grandmother", "grandfather", "mum", "mom",
       "mother", "dad", "father", "sister", "brother", "niece", "nephew", "wife", "husband", "son", "daughter"}
WORK = {"work", "office", "boss", "colleague", "coworker", "manager", "job"}


def circle(how_known, name):
    """The circle the note's own words put a new person in, under the names the ledger uses."""
    words = re.findall(r"[^\W\d_]+", f"{how_known} {name}".lower())
    if KIN.intersection(words):
        return ["family"]
    if WORK.intersection(words):
        return ["work"]
    if any(w.startswith("neighbo") for w in words):
        return ["neighbours"]
    left = re.sub(r"^(?:(?:from|at|in|my|the) +)+", "", how_known.lower().strip()).strip()
    return [left] if left else []


def known_name(name, ledger_names):
    """The ledger's own spelling of a name. A short name counts when all its words are in exactly one ledger name."""
    for n in ledger_names:
        if key(n) == key(name):
            return n
    words = lambda text: set(re.findall(r"[^\W\d_]+", text.lower()))
    fits = [n for n in ledger_names if words(name) and words(name) <= words(n)]
    return fits[0] if len(fits) == 1 else name


def from_copied(found, ledger_names):
    """What the model on the Sprite copied from a note, as `file` takes it. Only a giver new to the ledger gets an entry in
    `people`; `file` saves everyone else by name and leaves their circles alone."""
    known, gifts, people = {key(n) for n in ledger_names}, [], {}
    for g in found.get("gifts") if isinstance(found.get("gifts"), list) else []:
        if not isinstance(g, dict):
            continue
        giver = known_name(_words(g.get("giver")), ledger_names)
        present = [known_name(n, ledger_names) for n in _list(g.get("present"))]
        gifts.append({"item": g.get("item"), "giver": giver, "store": g.get("store"),
                      "present": [n for n in present if key(n) != key(giver)]})
        if giver and key(giver) not in known:
            people.setdefault(key(giver), {"name": giver, "circles": circle(_words(g.get("how_known")), giver)})
    return {"gifts": gifts, "people": list(people.values())}


def _past(value):
    day = _day(value)
    return day if day and day <= now().date().isoformat() else None


def _day(value):
    try:
        return dt.date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        return None
