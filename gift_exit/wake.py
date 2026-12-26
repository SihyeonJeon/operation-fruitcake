"""Waking up. A gift that is still undecided gets one wake-up before its last day; a planned
present gets one on its day. Each is a cron entry the platform holds while the Sprite sleeps."""
import datetime as dt
import json
import re
import subprocess

from . import config
from .records import DECIDED, now, stamp

PREFIX = "gift-"


class Automations:
    """`sprite-env automation`, run from inside the Sprite. No token is involved."""

    def __init__(self, run=subprocess.run):
        self.run = run

    def _call(self, *words):
        got = self.run([config.SPRITE_ENV, "automation", *words], capture_output=True, text=True, timeout=30)
        if got.returncode:
            raise RuntimeError(f"sprite-env automation {words[0]}: {(got.stderr or got.stdout).strip()[:300]}")
        return json.loads(got.stdout) if got.stdout.strip() else {}

    def names(self):
        return {a["name"] for a in self._call("list").get("data", [])}

    def create(self, name, at):
        self._call("create", name, "--cron", f"{at.minute} {at.hour} {at.day} {at.month} *", "--exec",
                   "--timeout", "120", "--after", "sleep_if_woken", "--", str(config.ROOT / "deploy" / "wake.sh"))

    def delete(self, name):
        self._call("delete", name)


def parse(text):
    return dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def at_day(day):
    hour, minute = map(int, config.WAKE_TIME_UTC.split(":"))
    return dt.datetime(day.year, day.month, day.day, hour, minute, tzinfo=dt.timezone.utc)


def before(last_day, moment=None):
    """When to wake for a last day: a week ahead, or the next morning when a week is already gone."""
    moment = moment or now()
    at = at_day(last_day - dt.timedelta(days=config.WAKE_DAYS_BEFORE))
    if at <= moment:
        at = at_day(moment.date())
        if at <= moment:
            at += dt.timedelta(days=1)
    return at if at.date() <= last_day else None


class Waker:
    def __init__(self, records, automations=None):
        self.records, self.automations = records, automations or Automations()

    def set(self, gift_id, at, why):
        """Replaces whatever wake-up the gift had."""
        with self.records.write() as db:
            db.execute("delete from wakes where gift_id=? and done is null", (gift_id,))
            if at:
                db.execute("insert into wakes(gift_id,at,why) values(?,?,?)", (gift_id, stamp(at), why))
        return self.sync()

    def clear(self, gift_id):
        return self.set(gift_id, None, "")

    def pending(self):
        return self.records.rows("select * from wakes where done is null order by at")

    def sync(self):
        """Makes the platform's schedule match the records. Gifts due at the same minute share an
        entry, and only the nearest are scheduled: a Sprite holds ten, and every wake-up brings
        the next ones in."""
        ahead = sorted({w["at"] for w in self.pending() if parse(w["at"]) > now()})[:config.MAX_AUTOMATIONS]
        want = {PREFIX + re.sub(r"\D", "", at)[:12]: parse(at) for at in ahead}
        try:
            have = {n for n in self.automations.names() if re.fullmatch(PREFIX + r"\d{12}", n)}
            for name in have - want.keys():
                self.automations.delete(name)
            for name in want.keys() - have:
                self.automations.create(name, want[name])
        except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as error:
            return str(error)
        return ""

    def run_due(self):
        """Writes what is due into the journal. Safe to call twice; a wake-up is written once."""
        written = []
        for wake in self.pending():
            if parse(wake["at"]) > now():
                continue
            gift = self.records.gift(wake["gift_id"])
            with self.records.write() as db:
                first = db.execute("update wakes set done=? where id=? and done is null", (stamp(), wake["id"])).rowcount
                if first and gift and gift["state"] not in DECIDED:
                    db.execute("insert into journal(at,gift_id,text) values(?,?,?)", (stamp(), gift["id"], wake["why"]))
                    written.append(wake["why"])
        return written
