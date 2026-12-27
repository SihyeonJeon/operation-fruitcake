"""Who gave what, kept for years in one SQLite file on the Sprite's disk."""
import datetime as dt
import json
import sqlite3
import threading
from contextlib import contextmanager

from . import config

DECIDED = ("returned", "passed on", "kept")

SCHEMA = """
create table if not exists people(
  id integer primary key, name text not null, circles text not null default '[]',
  likes text not null default '', occasions text not null default '[]');
create table if not exists gifts(
  id integer primary key, item text not null, giver_id integer not null references people(id),
  store text not null default '', received text not null, present text not null default '[]',
  said text not null default '', state text not null default 'undecided',
  bought text, last_day text, last_day_from text, planned_for integer references people(id), planned_day text,
  passed_to integer references people(id));
create table if not exists files(
  id integer primary key, gift_id integer not null references gifts(id), kind text not null,
  name text not null, place text not null, ref text not null, added text not null);
create table if not exists history(
  id integer primary key, gift_id integer not null references gifts(id), at text not null,
  kind text not null, body text not null);
create table if not exists wakes(
  id integer primary key, gift_id integer not null references gifts(id), at text not null,
  why text not null, done text);
create table if not exists journal(
  id integer primary key, at text not null, gift_id integer references gifts(id), text text not null);
create table if not exists pages(
  url text primary key, store text not null, fetched text not null, status integer not null,
  sha256 text, error text);
create table if not exists fetches(
  sha256 text not null, fetched text not null, url text not null, store text not null, primary key(sha256, fetched));
create table if not exists counts(day text not null, kind text not null, n integer not null, primary key(day, kind));
create table if not exists drafts(
  id text primary key, at text not null, name text not null, type text not null, note text not null, items text not null);
create table if not exists answers(key text primary key, at text not null, body text not null);
insert or ignore into fetches select sha256, fetched, url, store from pages where sha256 is not null;
"""


def now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def stamp(moment=None):
    return (moment or now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def key(name):
    return " ".join(name.casefold().split())


class Records:
    def __init__(self, path=None):
        self.path = path or config.DATA / "records.sqlite3"
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, timeout=20)
        self.db.row_factory = sqlite3.Row
        self.db.execute("pragma synchronous=full")
        self.db.executescript(SCHEMA)
        if "bought" not in {c["name"] for c in self.rows("pragma table_info(gifts)")}:
            with self.write() as db:
                db.execute("alter table gifts add column bought text")

    @contextmanager
    def write(self):
        with self.lock, self.db:
            yield self.db

    def rows(self, sql, *args):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    def one(self, sql, *args):
        found = self.rows(sql, *args)
        return found[0] if found else None

    # people
    @staticmethod
    def _person(row):
        if row:
            row["circles"] = json.loads(row["circles"])
            row["occasions"] = json.loads(row["occasions"])
        return row

    def people(self):
        return [self._person(r) for r in self.rows("select * from people order by id")]

    def person(self, id):
        return self._person(self.one("select * from people where id=?", id))

    def person_named(self, name):
        return next((p for p in self.people() if key(p["name"]) == key(name)), None)

    def save_person(self, name, circles=(), likes="", occasions=()):
        """Adds a person, or adds what is new to the one already recorded under this name."""
        name = " ".join(name.split())
        old = self.person_named(name)
        with self.write() as db:
            if old:
                known = {key(c) for c in old["circles"]}
                circles = old["circles"] + [c for c in circles if key(c) not in known]
                likes = "; ".join(x for x in (old["likes"], likes) if x) if likes != old["likes"] else likes
                occasions = old["occasions"] + [o for o in occasions if o not in old["occasions"]]
                db.execute("update people set circles=?,likes=?,occasions=? where id=?",
                           (json.dumps(circles), likes, json.dumps(occasions), old["id"]))
                return old["id"]
            return db.execute("insert into people(name,circles,likes,occasions) values(?,?,?,?)",
                              (name, json.dumps(list(circles)), likes, json.dumps(list(occasions)))).lastrowid

    # gifts
    @staticmethod
    def _gift(row):
        if row:
            row["present"] = json.loads(row["present"])
        return row

    def gifts(self):
        return [self._gift(r) for r in self.rows("select * from gifts order by id")]

    def gift(self, id):
        return self._gift(self.one("select * from gifts where id=?", id))

    def add_gift(self, item, giver_id, store="", received=None, present=(), said="", bought=None):
        with self.write() as db:
            return db.execute(
                "insert into gifts(item,giver_id,store,received,present,said,bought) values(?,?,?,?,?,?,?)",
                (item, giver_id, store, received or now().date().isoformat(), json.dumps(list(present)), said, bought)).lastrowid

    def set_gift(self, id, **fields):
        names = ",".join(f"{k}=?" for k in fields)
        with self.write() as db:
            db.execute(f"update gifts set {names} where id=?", (*fields.values(), id))

    # what was worked out, and what the owner decided
    def note(self, gift_id, kind, body):
        with self.write() as db:
            db.execute("insert into history(gift_id,at,kind,body) values(?,?,?,?)",
                       (gift_id, stamp(), kind, json.dumps(body, ensure_ascii=False)))

    def history(self, gift_id):
        found = self.rows("select * from history where gift_id=? order by id", gift_id)
        for row in found:
            row["body"] = json.loads(row["body"])
        return found

    def latest(self, gift_id, kind):
        row = self.one("select * from history where gift_id=? and kind=? order by id desc limit 1", gift_id, kind)
        return {"at": row["at"], **json.loads(row["body"])} if row else None

    def shown_pages(self):
        """Hashes of the pages whose sentences some gift is showing now."""
        latest = self.rows("select body from history where id in (select max(id) from history where kind='store' group by gift_id)")
        return {c.get("sha256") for row in latest for c in json.loads(row["body"]).get("claims", [])} - {None, ""}

    # what strangers can use up in a day
    def take(self, kind, limit):
        """Counts one use today, unless the day's limit is reached. The check and the count are one
        statement, so requests that arrive together can't both take the last one."""
        with self.write() as db:
            return limit > 0 and db.execute(
                "insert into counts(day,kind,n) values(?,?,1) on conflict(day,kind) do update set n=n+1 where n<?",
                (now().date().isoformat(), kind, limit)).rowcount == 1

    def used(self, kind):
        row = self.one("select n from counts where day=? and kind=?", now().date().isoformat(), kind)
        return row["n"] if row else 0

    def clear(self):
        with self.write() as db:
            for table in ("journal", "wakes", "history", "files", "drafts", "gifts", "people"):
                db.execute(f"delete from {table}")
