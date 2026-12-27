"""One candidate look for the home page, at /a: a plain official form page with the sweater on it. It reads the same
state as the plain page and changes nothing. The values in data/frame_a.css are measured on USWDS and VA.gov."""
import datetime as dt
from functools import lru_cache
from html import escape as e
from pathlib import Path
from random import Random

from . import config
from .garment import fringe
from .sweater import drawing

DATA = Path(__file__).parent / "data"
FILES = {"/a/style.css": ("frame_a.css", "text/css; charset=utf-8"),
         "/a/regular.woff2": ("fonts/PublicSans-Regular.woff2", "font/woff2"),
         "/a/bold.woff2": ("fonts/PublicSans-Bold.woff2", "font/woff2")}
COLUMNS = ("Case", "Gift", "Given by", "Store", "Status", "Last day to return")
CHECK_INS = 3
# The tinsel in units of the sweater's drawing. The longest stroke is as long as the strip is high.
TILE, DROP, LONGEST = 2400, 93, 84


def file(path):
    """(bytes, type) of a file this look needs, or None."""
    if path == "/a/tinsel.svg":
        return tinsel().encode(), "image/svg+xml"
    if path in FILES:
        name, kind = FILES[path]
        return (DATA / name).read_bytes(), kind
    return None


@lru_cache(maxsize=1)
def tinsel():
    """A strip that repeats sideways without a seam: what crosses one end is drawn at the other end too."""
    rnd, spots = Random("band"), []
    for low, high, count in ((46, 68, 340), (54, LONGEST, 480)):  # two rows, as long and as close as the collar's
        for k in range(count):
            long = rnd.uniform(low, high)
            spots.append(((k + rnd.uniform(-.3, .3)) * TILE / count, rnd.uniform(-9, 0), rnd.uniform(-.36, .36) * long, long))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {TILE} {DROP}" width="{TILE}" height="{DROP}">'
            f'<g id="strip">{fringe("band", spots, 6, 10)}</g><use href="#strip" x="-{TILE}"/><use href="#strip" x="{TILE}"/></svg>')


def day(text):
    """2027-03-25 as 25 March 2027. Takes a full timestamp too."""
    found = dt.date.fromisoformat(text[:10])
    return f"{found.day} {found:%B %Y}"


def status(g):
    if g["state"] == "planned":
        return f'Rehoming with {g["planned"]["person"]["name"]} on {day(g["planned"]["day"])}'
    if g["state"] == "returned":
        return f'Returned to {g["store"]}' if g["store"] else "Returned"
    if g["state"] == "passed on":
        return f'Rehomed with {g["passed_to"]["name"]}'
    return {"undecided": "In custody", "kept": "Kept"}[g["state"]]


def docket(gifts):
    """One table. On a narrow screen the style turns each row into a card, and the label in each cell comes on show."""
    rows = []
    for g in sorted(gifts, key=lambda g: (g["last_day"] is None, (g["last_day"] or {}).get("day"), g["id"])):
        cells = (f'{g["id"]:04d}', f'<a href="/gift/{g["id"]}">{e(g["item"])}</a>', e(g["giver"]["name"]), e(g["store"] or "store unknown"),
                 e(status(g)), day(g["last_day"]["day"]) if g["last_day"] else "")
        rows.append("<tr>" + "".join(f"<td>{cell}</td>" if name == "Gift" else f"<td><b>{name}</b> {cell}</td>"
                                     for name, cell in zip(COLUMNS, cells)) + "</tr>")
    head = "".join(f'<th scope="col">{name}</th>' for name in COLUMNS)
    return f'<table class="docket"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>'


def check_ins(s):
    gifts, lines = {g["id"]: g for g in s["gifts"]}, []
    for wake in sorted(s["wakes"], key=lambda w: w["at"])[:CHECK_INS]:
        g = gifts[wake["gift_id"]]
        last = f' Last day to return {day(g["last_day"]["day"])}.' if g["last_day"] else ""
        lines.append(f'<li>{day(wake["at"])}: {e(g["item"])}.{last}</li>')
    if not lines:
        return "<p>Nothing is due.</p>"
    return f'<p>The handler wakes itself before a gift\'s last day.</p><ul class="checkins">{"".join(lines)}</ul>'


def show(s, host):
    name = e(config.PRODUCT_NAME)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name}</title><link rel="stylesheet" href="/sweater.css"><link rel="stylesheet" href="/a/style.css"></head><body>
<div class="band"><p>Not a government website. The household on this page is invented.</p></div>
<div class="tinsel" aria-hidden="true"></div>
<main>
<h1>{name}</h1>
<p class="intro">A protection program for gifts you did not want. Each one gets a case file, then a way back to the store that leaves the giver out, or a new home outside the giver's circles.</p>
<h2>The handler's sweater</h2>
<p>Every gift in custody is pinned to it. When a gift is returned or rehomed, the pin comes off and the thread stays.</p>
<div class="sweater">{drawing(s["gifts"])}</div>
<h2>Gifts on file</h2>
{docket(s["gifts"])}
<h2>Next check-ins</h2>
{check_ins(s)}
<p class="act"><a class="button" href="/#add">Open a new case</a></p>
</main>
<footer class="who">
<p class="where">{e(host)}</p>
<p class="what">An unofficial program, run by one agent on a Fly.io Sprite.</p>
<ul><li><a href="/">The plain page</a></li><li><a href="/evidence.txt">Store sentences on file</a></li><li><a href="/state.json">State as JSON</a></li></ul>
</footer></body></html>"""
