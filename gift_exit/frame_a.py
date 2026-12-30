"""The site as plain official form pages with the sweater on the first one. Like page.py it draws the data of view.py and
decides nothing. GIFT_EXIT_LOOK picks between the two. The values in data/frame_a.css are measured on USWDS, VA.gov and GOV.UK.

Each page is a function that returns (title, body, the address its side link points to, and for a page below one of those
the address of that one); `render` puts the frame around it. A `message` is a messages.Message or None."""
import hashlib
from functools import lru_cache
from html import escape as e
from pathlib import Path
from random import Random

from . import config, page, rules
from .garment import fringe
from .sweater import drawing
from .view import day

DATA = Path(__file__).parent / "data"
FILES = {"/a/style.css": ("frame_a.css", "text/css; charset=utf-8"),
         "/a/regular.woff2": ("fonts/PublicSans-Regular.woff2", "font/woff2"),
         "/a/bold.woff2": ("fonts/PublicSans-Bold.woff2", "font/woff2")}
CHECK_INS = 3
SILENT = "The store's page does not say."
READS_ONE = '<p class="wait">This looks at the store\'s pages and can take up to 5 seconds.</p>'
READS_ALL = '<p class="wait">This works out every gift again and can take up to 30 seconds.</p>'
# The slowest of three runs each on the Sprite on 2026-12-30 (photo 6.78 s, thank-you 3.67 s), rounded up to the next 5. A note also
# has each new gift worked out: a note with two gifts took 12.46 s and 13.21 s through the form that day.
LOCAL_SECONDS = {"note": 20, "photo": 10, "thanks": 5}
LOCAL_DOES = {"note": "reads this, and the agent then works out each gift", "photo": "reads this", "thanks": "writes this"}
# The tinsel in units of the sweater's drawing. The longest stroke is as long as the strip is high, and the strip is
# long enough for a window 1920 px wide, where it is 28 px high.
LONG, DROP, LONGEST = 6400, 93, 84
SIDE = (("/", "Gifts on file"), ("/people", "Known associates"), ("/ask", "Ask the stores"))
FOOT = (*SIDE, ("/evidence.txt", "Store sentences on file"), ("/state.json", "State as JSON"))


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
    """The strip under the band, from one seed. In a window wider than the strip it goes on from its start without a
    seam: what crosses one end is drawn at the other end too."""
    rnd, spots = Random("band"), []
    for low, high, count in ((46, 68, 907), (54, LONGEST, 1280)):  # two rows, as long and as close as the collar's
        for k in range(count):
            long = rnd.uniform(low, high)
            spots.append(((k + rnd.uniform(-.3, .3)) * LONG / count, rnd.uniform(-9, 0), rnd.uniform(-.36, .36) * long, long))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {LONG} {DROP}" width="{LONG}" height="{DROP}">'
            f'<g id="strip">{fringe("band", spots, 6, 10, step=14, dry=0)}</g><use href="#strip" x="-{LONG}"/><use href="#strip" x="{LONG}"/></svg>')


@lru_cache(maxsize=1)
def style():
    """The style sheet's address, which changes with its content, so no browser keeps an old one."""
    return "/a/style.css?" + hashlib.sha256((DATA / "frame_a.css").read_bytes()).hexdigest()[:8]


# --- pieces

def moment(text, seconds=False, zone=" UTC"):
    return f'<time datetime="{e(text)}">{day(text)}, {e(text[11:19 if seconds else 16])}{zone}</time>'


def link(url, words):
    return f'<a href="{e(url)}" rel="nofollow">{e(words)}</a>'


def quoted(text):
    return f"“{e(text)}”"


def source(row):
    """Where a store's sentence stands: the store's page, when it was read, and the agent's own copy of the place."""
    seen = f' <a href="{e(page.proof(row))}">See it where the agent read it</a>' if row.get("on_show", True) else ""
    return f'{link(row["url"], "The store\'s page")}, read {moment(row["fetched"])}.{seen}'


def told_by(a):
    """Where a person's account stands."""
    points = f', {a["points"]} point{"" if a["points"] == 1 else "s"}' if a["points"] is not None else ""
    return f'{link(a["url"], a["where"])}{", " + day(a["date"]) if a["date"] else ""}{points} when read on {day(a["seen"])}'


def listed(columns, rows, named=True, kind="list"):
    """Several things of one kind. On a narrow screen the style turns each row into a block: the first cell heads it
    when it names the row, and the label in each other cell comes on show."""
    head = "".join(f'<th scope="col">{name}</th>' for name in columns)
    cell = lambda k, x: f'<td class="name">{x}</td>' if named and not k else f"<td><b>{columns[k]}</b> {x}</td>" if x else "<td></td>"
    body = "".join("<tr>" + "".join(cell(k, x) for k, x in enumerate(row)) + "</tr>" for row in rows)
    return f'<table class="{kind}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def record(rows):
    """One thing, a field a row. A row is (name, value) or (name, value, id)."""
    body = "".join(f'<tr{f" id={chr(34)}{row[2]}{chr(34)}" if row[2:] else ""}><th scope="row">{row[0]}</th><td>{row[1]}</td></tr>' for row in rows)
    return f'<table class="record"><tbody>{body}</tbody></table>'


def button(words, main=False):
    return f'<button class="{"button" if main else "button outline"}">{e(words)}</button>'


def form(action, inside, words, main=False, files=False):
    kind = ' enctype="multipart/form-data"' if files else ""
    return f'<form method="post" action="{e(action)}"{kind}>{inside}<p class="row">{button(words, main)}</p></form>'


def notice(message, more=""):
    """What the service answered to the last form."""
    if not message:
        return ""
    return f'<p role="status"{"" if message.done else " class={0}refusal{0}".format(chr(34))}>{e(message.text)}{more}</p>'


def status(g):
    if g["state"] == "planned":
        return f'Rehoming with {g["planned"]["person"]["name"]} on {day(g["planned"]["day"])}'
    if g["state"] == "returned":
        return f'Returned to {g["store"]}' if g["store"] else "Returned"
    if g["state"] == "passed on":
        return f'Rehomed with {g["passed_to"]["name"]}'
    return {"undecided": "In custody", "kept": "Kept"}[g["state"]]


def facts(g=None, bought=False):
    """The fields of the plain page, with the giver named as in the tables."""
    return page.facts(g, bought).replace("<label>From ", "<label>Given by ")


def occasion(o):
    return f'{e(o["name"])}, {day(o["date"])}' if o else "no occasion recorded"


def render(host, title, body, here=None, under=None, local_model=""):
    """The frame of every page. `here` is None on the home page, which has no side navigation. `local_model` is the name
    of a model that runs on this Sprite."""
    name = e(config.PRODUCT_NAME)
    if here is not None:
        mark = {here: ' aria-current="page"', under: ' aria-current="true"'}
        side = "".join(f'<li><a href="{to}"{mark.get(to, "")}>{words}</a></li>' for to, words in SIDE)
        body = f'<div class="columns"><nav class="side"><ul>{side}</ul></nav><main>{body}</main></div>'
    else:
        body = f"<main>{body}</main>"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{f"{e(title)} | " if title else ""}{name}</title><link rel="stylesheet" href="/sweater.css"><link rel="stylesheet" href="{style()}"></head><body>
<div class="band"><p>Not a government website. The household on this page is invented.</p></div>
<div class="tinsel" aria-hidden="true"></div>
{body}
<footer class="who">
<p class="where">{e(host)}</p>
<p class="what">An unofficial program, run by one agent on a Fly.io Sprite.{f" Its model, {e(local_model)}, runs on this Sprite{chr(39)}s own processor." if local_model else ""}</p>
<ul>{"".join(f'<li><a href="{to}">{words}</a></li>' for to, words in FOOT)}</ul>
</footer></body></html>"""


# --- home

DOCKET = ("Case", "Gift", "Given by", "Store", "The refund", "Status", "Last day to return")


REFUND = {"giver told": "Can go to the giver, and the store tells them", "giver": "Can go to the giver", "you": "Reaches you", "silent": SILENT}


def refund(g):
    """Where the store's page sends the money for a gift still in custody, in the fewest words."""
    return REFUND.get(g.get("refund"), "")


def docket(gifts):
    """On a narrow screen the name heads each block. The case number then stands after it, so that it is read there too."""
    if not gifts:
        return "<p>No gifts on file.</p>"
    rows = []
    for g in sorted(gifts, key=lambda g: (g["last_day"] is None, (g["last_day"] or {}).get("day"), g["id"])):
        case = f'{g["id"]:04d}'
        rest = (e(g["giver"]["name"]), e(g["store"] or "store unknown"), refund(g), e(status(g)), day(g["last_day"]["day"]) if g["last_day"] else SILENT)
        rows.append(f'<tr><td class="wide">{case}</td><td class="name"><a href="/gift/{g["id"]}">{e(g["item"])}</a>'
                    f'<span class="narrow"><b>Case</b> {case}</span></td>'
                    + "".join(f"<td><b>{name}</b> {cell}</td>" for name, cell in zip(DOCKET[2:], rest)) + "</tr>")
    head = "".join(f'<th scope="col">{name}</th>' for name in DOCKET)
    return f'<table class="list docket"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table>'


def check_ins(s):
    gifts, lines = {g["id"]: g for g in s["gifts"]}, []
    for wake in sorted(s["wakes"], key=lambda w: w["at"])[:CHECK_INS]:
        g = gifts[wake["gift_id"]]
        last = f' Last day to return {day(g["last_day"]["day"])}.' if g["last_day"] else ""
        lines.append(f'<li>{day(wake["at"])}: {e(g["item"])}.{last}</li>')
    if not lines:
        return "<p>Nothing is due.</p>"
    return ("<p>The handler wakes itself before a gift's last day, and on the day a planned gift goes out.</p>"
            f'<ul class="checkins">{"".join(lines)}</ul>')


def reads_here(s, kind):
    """What a form for the model on this Sprite says about the wait."""
    if not s["connected"]["model_on_sprite"]:
        return ""
    return f'<p class="wait">A model on this Sprite\'s own processor {LOCAL_DOES[kind]}. It can take up to {LOCAL_SECONDS[kind]} seconds.</p>'


def intake(s):
    model = s["connected"]["model"]
    used = ", ".join(f'{x["used"]} of {x["limit"]} {x["name"]}' for kind, x in s["limits"].items() if kind in ("note", "photo", "model"))
    note = ('<textarea name="note" maxlength="2000" required aria-labelledby="tell" '
            'placeholder="Aunt Carol gave me a waffle maker from Target and Dave from work gave me a candle"></textarea>')
    photo = ('<p><label>The present or its gift receipt <input type="file" name="photo" '
             'accept="image/jpeg,image/png,image/webp,image/heic,image/heif" required></label></p>'
             '<p><label>Anything to add <input name="note" maxlength="160"></label></p><p>You check every field before the gift is added.</p>')
    by_model = f"""
<h3 id="tell">Tell it in your own words</h3>
{form("/note", note, "Read the note", main=True)}{reads_here(s, "note")}
<h3>Or send a photo</h3>
{form("/photo", photo, "Read the photo", files=True)}{reads_here(s, "photo")}""" if model else ""
    return f"""<h2 id="new">Open a new case</h2>{by_model}
<h3 id="typed">{"Or fill" if model else "Fill"} in the form</h3>
{form("/gift", facts(), "Add to the file", main=True)}{READS_ONE}{page.store_names(s)}
{f"<p>Used today: {e(used)}.</p>" if model else ""}
<p id="reset">The household on this page is invented. Anyone can write to it, and anyone can put it back as it was.</p>
{form("/reset", "", "Reset the household")}{READS_ALL}
{"" if s["connected"]["pinecone"] else '<p class="refusal">Not connected yet: Pinecone.</p>'}"""


def home(s, message=None, offer_form=False):
    woke = "".join(f'<li>{moment(j["at"])}: {e(j["text"])}</li>' for j in s["journal"])
    return "", f"""
<h1>{e(config.PRODUCT_NAME)}</h1>
{notice(message, page.TYPED if offer_form else "")}
<p class="intro">A protection program for gifts you did not want. Each one gets a case file, then a way back to the store that leaves the giver out, or a new home outside the giver's circles.</p>
<h2>The handler's sweater</h2>
<p>Every gift in custody is pinned to it. When a gift is returned or rehomed, the pin comes off and the thread stays.</p>
<div class="sweater">{drawing(s["gifts"])}</div>
<p class="act"><a class="button" href="#new">Open a new case</a></p>
<h2 id="gifts">Gifts on file</h2>
{docket(s["gifts"])}
{intake(s)}
<h2>Next check-ins</h2>
{check_ins(s)}
{f'<h2>What woke it</h2><ul class="checkins">{woke}</ul>' if woke else ""}"""


# --- one gift

SAYS = "The store's page says"


def routes(b):
    """The sentences about the money, sorted by whether the giver is in them."""
    out = []
    if b["quiet"]:
        out.append("<h3>Routes that leave the giver out of the money</h3>" + listed(("Route", SAYS, "Source"), [
            (f'{e("Take it back " + r["way"] if r["way"] else "Return it")}. The refund reaches you.', quoted(r["sentence"]), source(r)) for r in b["quiet"]]))
    if b["loud"]:
        words = {"giver": "The money goes to the giver", "either": "The money can go to either of you; ask for the gift card"}
        out.append("<h3>Ways to stay away from</h3>" + listed(("Route", SAYS, "Source"), [
            (f'{e(words[r["to"]] + (" " + r["way"] if r["way"] and r["to"] == "giver" else ""))}{", and the store tells them" if r["tells"] else ""}.',
             quoted(r["sentence"]), source(r)) for r in b["loud"]]))
    return "".join(out)


def answers(b):
    """One row a question. A sentence about the money that already stands under a route above isn't said twice. Under
    each sentence stands the way to the agent's copy of its place; the pages and the hours they were read stand once,
    under the table."""
    above = {r["sentence"] for r in (*b["quiet"], *b["loud"])}
    shown = [c for c in b["claims"] if c["sentence"] and (c["topic"] != "money" or c["sentence"] not in above)]
    where = lambda c: f'<a href="{e(page.proof(c))}">See it where the agent read it</a>' if c.get("on_show", True) else source(c)
    rows = []
    for topic, label in rules.TOPICS.items():
        said = []
        for c in (c for c in shown if c["topic"] == topic):
            doubt = f'<br>It can\'t be told from the sentence whether this covers the gift. {e(c["why"])}' if c["covers"] == "unsure" else ""
            said.append(f'<li>{quoted(c["sentence"])}{doubt}<br>{where(c)}</li>')
        plain = next((e(c["statement"]) for c in b["claims"] if c["topic"] == topic and not c["sentence"]), "")
        if said or plain:
            rows.append((label, f'<ul class="said">{"".join(said)}</ul>' if said else plain))
    out = ["<h3>What the store's page says</h3>", listed(("Question", SAYS), rows, kind="list grouped")]
    read = {c["url"]: c["fetched"] for c in shown if c.get("on_show", True)}
    if len(read) == 1:
        out.append("".join(f'<p>Read from {link(url, "the store\'s page")} on {moment(at)}.</p>' for url, at in read.items()))
    elif read:
        out.append("<p>Read from these pages of the store:</p><ul>" + "".join(f"<li>{link(url, url)}, {moment(at)}</li>" for url, at in read.items()) + "</ul>")
    if b["other_goods"]:
        n, why = len(b["other_goods"]), " ".join(dict.fromkeys(b["other_goods"]))
        out.append(f'<p>{n} more {"sentence gives a day" if n == 1 else "sentences give days"} for other goods. {e(why)}</p>')
    out.append(f'<p>Sentences picked by {e(b["reader"])}, then found again word for word in the page.</p>')
    if b["limited"]:
        out.append(f'<p class="refusal">{e(b["limited"])} Until then word patterns pick the sentences.</p>')
    return "".join(out)


def way_back(b):
    if not b:
        return "<p>Not worked out yet.</p>"
    if not b["store"]:
        return "<p>You haven't said which store it came from.</p>"
    if b["store"] not in rules.STORES:
        return f'<p>{e(b["store"])} isn\'t on the list of stores this agent reads.</p>'
    out = [routes(b)]
    if b["read"]:
        out.append(answers(b))
    else:
        why = "".join(f'<li>{link(u["url"], u["url"])}: {e(u["why"])}</li>' for u in b["unread"])
        out.append(f"<p>This Sprite could not read the store's page.</p><ul>{why}</ul>")
        if b["earlier"]:
            c = b["earlier"]
            out.append('<h3>An earlier capture</h3><p>Copied on another machine. The page may have changed since.</p>' + listed(
                ("Sentence", "Source and date"), [(quoted(x), f'{link(c["url"], "The store\'s page")}, copied {moment(c["captured"])}') for x in c["sentences"]], named=False))
    if b["accounts"]:
        out.append("<h3>What people report</h3><p>One person's account each. None of these is the store's rule.</p>"
                   + listed(("Sentence", "Source and date"), [(quoted(a["quote"]), told_by(a)) for a in b["accounts"]], named=False))
    return "".join(out)


def new_home(g):
    on, rows = g["way_on"], []
    for p in on["people"]:
        inside = "" if p["occasion"] else '<p><label>Day <input type="date" name="day" required></label></p>'
        plan = form(f'/gift/{g["id"]}/plan', f'<input type="hidden" name="person" value="{p["id"]}">{inside}', f'Plan it for {p["name"]}') if g["open"] else ""
        rows.append((e(p["name"]), e(p["likes"]), occasion(p["occasion"]), *([plan] if g["open"] else [])))
    columns = ("Person", "Likes", "Next occasion", *(["Plan"] if g["open"] else []))
    out = ["<p>People outside the giver's circles, ordered by how well the gift fits what they like.</p>",
           listed(columns, rows, kind="list people") if rows else "<p>Nobody in the ledger is clear of the giver.</p>", f'<p>Order from: {e(on["how"])}.</p>']
    if on["refused"]:
        out.append("<h3>Not eligible</h3>" + listed(("Person", "Reason"), [(e(r["name"]), e(" ".join(r["why"]))) for r in on["refused"]]))
    out.append("<h3>Before it leaves the house</h3>" + listed(
        ("Check", "What people say", "Source"), [(e(r["about"]), quoted(r["quote"]), told_by(r)) for r in on["reminders"]]))
    return "".join(out)


def close(g, s):
    here = f'/gift/{g["id"]}'
    people = page.options([p for p in s["people"] if p["id"] != g["giver"]["id"]], "choose")
    decide = lambda state, words, main: (f'<form method="post" action="{here}/decide"><input type="hidden" name="state" value="{state}">{button(words, main)}</form>')
    return "".join((
        form(f"{here}/work", "", "Work it out again") + READS_ONE,
        form(f"{here}/day", '<p><label>Last day, if you know better <input type="date" name="day" required></label></p>', "Set the last day"),
        f'<div class="row">{decide("returned", "I returned it", True)}{decide("kept", "I\'m keeping it", False)}</div>',
        form(f"{here}/give", f'<p><label>Given to <select name="person" required>{people}</select></label></p>'
             '<p><label><input type="checkbox" name="already" value="1"> It has already happened</label></p>', "I gave it away"),
        form(f"{here}/file", '<p><label>Photo or paperwork <input type="file" name="file" accept="image/*,application/pdf" required></label></p>',
             "Keep it with the gift", files=True)))


def last_day(g):
    if not g["last_day"]:
        return SILENT
    found = (g["way_back"] or {}).get("last_day") or {}
    how = f'It is {found["how"]}. {found["why"]}' if g["last_day"]["from"] == "store" and found.get("sha256") else "As you told it."
    return f'{day(g["last_day"]["day"])}<br>{e(how)}'


def event(h):
    """One line of a gift's history as a sentence. A kind that isn't here reads as on the plain page."""
    kind, b = h["kind"], h["body"]
    if kind == "added":
        return f'Case opened. Given by {b["giver"]}.'
    if kind == "last day":
        return f'Last day set to {day(b["day"])}.'
    if kind == "planned":
        return f'Planned for {b["person"]} on {day(b["day"])}.'
    if kind == "refused":
        return f'Not given to {b["person"]}. {" ".join(b["why"])}'
    if kind == "decided":
        broken = f' Outside the circle rule: {" ".join(b["against_the_rule"])}' if b.get("against_the_rule") else ""
        return (f'Marked as given to {b["to"]}.' if b.get("to") else f'Marked as {b["state"]}.') + broken
    if kind == "thank-you":
        return "Thank-you note drafted."
    return f"{kind}: {page._event(b)}"


def gift(g, s, message=None):
    note = g["thank_you"]
    out = [f'<h1>{e(g["item"])}</h1>{notice(message)}', record((
        ("Case", f'{g["id"]:04d}'), ("Given by", e(g["giver"]["name"])),
        ("Received", day(g["received"]) + (f', bought {day(g["bought"])}' if g["bought"] else "")), ("Store", e(g["store"] or "store unknown")),
        ("Saw it opened", e(", ".join(p["name"] for p in g["present"]) or "nobody recorded")), ("What you said", quoted(g["said"]) if g["said"] else ""),
        ("Status", e(status(g))), ("Last day to return", last_day(g), "last-day"), ("Next check-in", moment(g["wake"]["at"]) if g["wake"] else "None"))),
        f'<h2 id="back">The way back to the store</h2>{way_back(g["way_back"])}']
    if g["way_on"]:
        out.append(f'<h2 id="on">A new home</h2>{new_home(g)}')
    if s["connected"]["model"]:
        here = s["connected"]["model_on_sprite"]  # that model thanks for the thought only; see agent.thank
        out.append('<h2 id="thanks">Cover story</h2>'
                   + ('<p>A thank-you note for the thought behind the gift.</p>' if here else '<p>A thank-you note that says only what you said you liked.</p>')
                   + form(f'/gift/{g["id"]}/thanks', '' if here else '<p><label>What you liked about it <input name="said" maxlength="400"></label></p>', "Draft it", main=True) + reads_here(s, "thanks")
                   + (record((("Draft", e(note["note"])),)) if note else ""))
    if g["open"]:
        out.append(f'<h2 id="decide">Close the case</h2>{close(g, s)}')
    if g["files"]:
        out.append("<h2>Files</h2><ul>" + "".join(f'<li>{e(f["name"])}, kept on {e(f["place"])}</li>' for f in g["files"]) + "</ul>")
    out.append("<h2>Case history</h2>" + listed(("When (UTC)", "What happened"), [
        (moment(h["at"], zone=""), e(event(h))) for h in g["history"]], named=False))
    return g["item"], "".join(out), "", "/"


# --- the other pages

def people(s, message=None):
    rows = [(e(p["name"]), e(", ".join(p["circles"]) or "none recorded"), e(p["likes"]), occasion(p["next_occasion"])) for p in s["people"]]
    fields = ('<p><label>Name <input name="name" required maxlength="60"></label></p><p><label>Circles <input name="circles" maxlength="120"></label></p>'
              '<p><label>Likes <input name="likes" maxlength="160"></label></p><p><label>Occasion <input name="occasion" maxlength="60"></label> '
              '<label>Date of the occasion <input type="date" name="date"></label></p>')
    return "Known associates", (
        f"<h1>Known associates</h1>{notice(message)}<p>The handler never rehomes a gift inside the giver's circles.</p>"
        + listed(("Name", "Circles", "Likes", "Next occasion"), rows) + "<h2>Add a person, or something new about one</h2>"
        + form("/person", fields, "Save", main=True)), "/people"


def ask(question="", hits=None, problem=""):
    out = ["<h1>Ask the stores</h1><p>Answers are sentences copied from the stores' own pages. Nothing is reworded.</p>"
           f'<form action="/ask"><p><label>Your question <input name="q" maxlength="200" required value="{e(question)}"></label></p>'
           f'<p class="row">{button("Ask", True)}</p></form>']
    if problem:
        out.append(f'<p class="refusal" role="alert">{e(problem)}</p>')
    elif hits:
        out.append(listed(("Store", SAYS, "Source"), [(e(h["store"]), quoted(h["sentence"]), source(h)) for h in hits]))
        if hits[0].get("among"):
            out.append(f'<p>{page.order_from(hits[0]["among"])}</p>')
    elif hits is not None:
        out.append("<p>No store sentence is on file yet.</p>")
    return "Ask the stores", "".join(out), "/ask"


def evidence(found, times, size, place):
    """One sentence the agent shows, marked in the lines around it on the store's page."""
    before, after, cut_before, cut_after = found.excerpt(place)
    lines = (f'“{page.CUT + " " if cut_before else ""}{e(before)}<mark id="sentence">{e(place["sentence"])}</mark>'
             f'{e(after)}{" " + page.CUT if cut_after else ""}”').split("\n")
    out = [f"<h1>On file: {e(found.store)}</h1>", record((
        ("Store's page", link(found.url, found.url)), ("Read (UTC)", "<br>".join(moment(t, True, "") for t in times)),
        ("SHA-256 of the page as fetched", e(found.sha256)), ("Size in bytes", f"{size:,}"),
        ("Heading it stood under", e(place["heading"])), ("Excerpt", "<br>".join(x for x in lines if x.strip())))),
        f'<p>It stands on the page {page._times(len(place["blocks"]))}. This is a short extract, and {page.CUT} marks where the page goes on. '
        "Tags are taken out, and spaces and curly quotes are evened out.</p>"]
    if len(place["pieces"]) > 1:
        out.append("<p>The page's markup keeps these pieces apart. The agent joined them, in this order:</p><ol>"
                   + "".join(f"<li>{e(p)}</li>" for p in place["pieces"]) + "</ol>")
    if place["data"]:
        out.append("<p>The page keeps this text as data inside a script, and a browser fills it in.</p>")
    return f"On file: {found.store}", "".join(out), ""


def photo(draft, s, message=None):
    """What the model read in a photo, with every field open to correction."""
    forms = "".join(form(f'/photo/{draft["id"]}/add', f'<input type="hidden" name="n" value="{n}">'
                         + facts({**g, "said": draft["note"], "received": draft["at"][:10]}, bought=True), "Add it", main=True)
                    for n, g in enumerate(draft["items"]) if g)
    return "Check what the photo says", f"""<h1>Check what the photo says</h1>{notice(message)}
<p>This was read in {e(draft["name"] or "your photo")}. Correct what is wrong and fill in what is missing. Nothing is added until you press the button.</p>
{forms}{page.store_names(s)}<p><a href="/">Leave it</a></p>""", ""


def sweater(s):
    return "The sweater", f'<h1>The sweater</h1><div class="sweater">{drawing(s["gifts"])}</div>', ""


def problem(title, text):
    return title, f'<h1>{e(title)}</h1><p class="refusal" role="alert">{e(text)}</p><p><a href="/">Back to the gifts</a></p>', ""
