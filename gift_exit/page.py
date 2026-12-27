"""Plain HTML over the data in view.py. Nothing here decides anything, so a new look replaces
this file and leaves the rest alone."""
from html import escape as e
from urllib.parse import urlencode

from . import config, rules


def shell(title, body):
    name = e(config.PLAIN_NAME)
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1"><title>{e(title)} | {name}</title></head>'
            f'<body><header><p><a href="/">{name}</a></p><nav><a href="/#gifts">Gifts</a> <a href="/people">People</a> '
            f'<a href="/ask">Ask the stores</a> <a href="/state.json">State as JSON</a></nav></header>'
            f'<main>{body}</main></body></html>')


def form(action, inside, button, extra=""):
    return f'<form method="post" action="{e(action)}"{extra}>{inside}<p><button>{e(button)}</button></p></form>'


def options(people, blank=""):
    first = f'<option value="">{e(blank)}</option>' if blank else ""
    return first + "".join(f'<option value="{p["id"]}">{e(p["name"])}</option>' for p in people)


def cite(row):
    there = f' <a href="{e(proof(row))}">See the sentence where the agent read it</a>' if row.get("on_show", True) else ""
    return (f'<blockquote cite="{e(row["url"])}"><p>{e(row["sentence"])}</p></blockquote>'
            f'<p><a href="{e(row["url"])}" rel="nofollow">The store\'s page</a>, read '
            f'<time datetime="{e(row["fetched"])}">{e(row["fetched"])}</time>.{there}</p>')


def proof(row):
    return f'/evidence/{row["sha256"]}?{urlencode({"q": row["sentence"]})}#sentence'


CUT = "[\u2026]"


def evidence(page, times, size, place):
    """One sentence the agent shows, marked in the lines around it on the store's page."""
    before, after, cut_before, cut_after = page.excerpt(place)
    lines = (f'{CUT + " " if cut_before else ""}{e(before)}<mark id="sentence">{e(place["sentence"])}</mark>'
             f'{e(after)}{" " + CUT if cut_after else ""}').split("\n")
    found = []
    if len(place["pieces"]) > 1:
        found.append("<p>The page's markup keeps these pieces apart. The agent joined them, in this order:</p><ol>"
                     + "".join(f"<li>{e(p)}</li>" for p in place["pieces"]) + "</ol>")
    if place["heading"]:
        found.append(f'<p>The heading the agent read above it: {e(place["heading"])}</p>')
    if place["data"]:
        found.append("<p>The page keeps this text as data inside a script, and a browser fills it in.</p>")
    return shell(f"{page.store}: the sentence on its page", f"""<h1>{e(page.store)}: the sentence on its page</h1>
<dl><dt>Page</dt><dd><a href="{e(page.url)}" rel="nofollow">{e(page.url)}</a></dd>
<dt>Fetched (UTC)</dt><dd>{", ".join(f'<time datetime="{e(t)}">{e(t)}</time>' for t in times)}</dd>
<dt>SHA-256 of the bytes that arrived</dt><dd><code>{e(page.sha256)}</code></dd>
<dt>Bytes that arrived</dt><dd>{size:,}</dd></dl>
<h2>The sentence and the text around it</h2>
<blockquote cite="{e(page.url)}">{"".join(f"<p>{x}</p>" for x in lines if x.strip())}</blockquote>
<p>It stands on the page {_times(len(place["blocks"]))}. This is a short extract, and {CUT} marks where the page goes on. Tags are taken out, and
spaces and curly quotes are evened out.</p>
{"".join(found)}""")


def _times(n):
    return "once" if n == 1 else f"{n} times"


TYPED = ' <a href="#typed">Go to the form</a>'


def facts(g=None, bought=False):
    """The fields of one gift, empty or filled in."""
    g = g or {}
    value = lambda name: f' value="{e(g[name])}"' if g.get(name) else ""
    return (f'''<p><label>Gift <input name="item" required maxlength="160"{value("item")}></label></p>
<p><label>From <input name="giver" required maxlength="60"></label></p>
<p><label>You know them through <input name="circles" required maxlength="120" placeholder="family, work"></label></p>
<p><label>Store <input name="store" list="stores" maxlength="60"{value("store")}></label></p>
<p><label>Received <input type="date" name="received"{value("received")}></label></p>
''' + (f'<p><label>Bought, if a receipt says <input type="date" name="bought"{value("bought")}></label></p>\n' if bought else "")
            + f'''<p><label>Who saw you open it <input name="present" maxlength="200" placeholder="names, with commas"></label></p>
<p><label>What you thought of it <input name="said" maxlength="160"{value("said")}></label></p>''')


def store_names(s):
    return '<datalist id="stores">' + "".join(f'<option value="{e(x)}">' for x in s["stores"]) + "</datalist>"


def photo(draft, s, message=""):
    """What the model read in a photo, with every field open to correction."""
    forms = "".join(form(f'/photo/{draft["id"]}/add', f'<input type="hidden" name="n" value="{n}">'
                         + facts({**g, "said": draft["note"], "received": draft["at"][:10]}, bought=True), "Add it")
                    for n, g in enumerate(draft["items"]) if g)
    return shell("Check what the photo says", f"""<h1>Check what the photo says</h1>
{f'<p role="status">{e(message)}</p>' if message else ''}
<p>This was read in {e(draft["name"] or "your photo")}. Correct what is wrong and fill in what is missing. Nothing is added until you press the button.</p>
{forms}{store_names(s)}<p><a href="/">Leave it</a></p>""")


def home(s, message="", offer_form=False):
    rows = "".join(
        f'<tr><th scope="row"><a href="/gift/{g["id"]}">{e(g["item"])}</a></th><td>{e(g["giver"]["name"])}</td>'
        f'<td>{e(g["store"] or "store unknown")}</td><td>{e(_where(g))}</td>'
        f'<td>{_day_link(g)}</td></tr>' for g in s["gifts"])
    journal = "".join(f'<li><time datetime="{e(j["at"])}">{e(j["at"])}</time> {e(j["text"])}</li>' for j in s["journal"])
    off = [n for n, on in (("the model", s["connected"]["model"]), ("Deepgram", s["connected"]["deepgram"]),
                           ("Box", s["connected"]["box"]), ("Pinecone", s["connected"]["pinecone"])) if not on]
    return shell("Gifts you did not want", f"""
<h1>Gifts you did not want</h1>
{f'<p role="status">{e(message)}{TYPED if offer_form else ""}</p>' if message else ''}
<p>Tell it who gave you what. It finds the way back to the store that leaves the giver out, or a person outside the giver's
circles who would like the thing.</p>
<p>The household on this page is invented. Anyone can write to it, and anyone can <a href="#reset">put it back as it was</a>.
Used today: {e(", ".join(f'{x["used"]} of {x["limit"]} {x["name"]}' for x in s["limits"].values()))}.</p>
<section id="due"><h2>What woke it</h2>{f'<ul>{journal}</ul>' if journal else '<p>Nothing has come due.</p>'}</section>
<section id="gifts"><h2>Gifts</h2><table><thead><tr><th scope="col">Gift</th><th scope="col">From</th><th scope="col">Store</th>
<th scope="col">Where it stands</th><th scope="col">Last day</th></tr></thead><tbody>{rows}</tbody></table></section>
<section id="add"><h2>Add a gift</h2>
{form('/note', '<p><label for="note">In your own words</label><br><textarea id="note" name="note" rows="3" cols="60" maxlength="2000" required placeholder="Aunt Carol gave me a waffle maker from Target and Dave from work gave me a candle"></textarea></p>', 'Read the note')}
{form('/memo', '<p><label for="memo">Or a voice memo</label> <input id="memo" type="file" name="memo" accept="audio/*" required></p>', 'Listen to it', ' enctype="multipart/form-data"')}
<h3>Or a photo</h3>
{form('/photo', """<p><label>The present or its gift receipt <input type="file" name="photo" accept="image/jpeg,image/png,image/webp,image/heic,image/heif" required></label></p>
<p><label>Anything to add <input name="note" maxlength="160"></label></p>
<p>You check every field before the gift is added.</p>""", 'Read the photo', ' enctype="multipart/form-data"')}
<h3 id="typed">Or fact by fact</h3>
{form('/gift', facts(), 'Add it')}{store_names(s)}</section>
<section id="reset"><h2>Start over</h2>{form('/reset', '<p>Puts the invented household back as it was.</p>', 'Put it back')}</section>
{f'<footer><p>Not connected yet: {e(", ".join(off))}.</p></footer>' if off else ''}""")


def _day_link(g):
    return f'<a href="/gift/{g["id"]}#last-day">{e(g["last_day"]["day"])}</a>' if g["last_day"] else ""


def _where(g):
    if g["planned"] and g["open"]:
        return f'goes to {g["planned"]["person"]["name"]} on {g["planned"]["day"]}'
    if g["passed_to"]:
        return f'passed on to {g["passed_to"]["name"]}'
    return g["state"]


def way_back(b, g):
    if not b:
        return "<p>Not worked out yet.</p>"
    if not b["store"]:
        return "<p>You haven't said which store it came from.</p>"
    if b["store"] not in rules.STORES:
        return f'<p>{e(b["store"])} isn\'t on the list of stores this agent reads.</p>'
    out = []
    if b["quiet"]:
        out.append("<h3>Ways that leave the giver out of the money</h3><ul>" + "".join(
            f'<li><p>{e(("Take it back " + r["way"]) if r["way"] else "Return it")}. The refund reaches you.</p>{cite(r)}</li>'
            for r in b["quiet"]) + "</ul>")
    if b["loud"]:
        words = {"giver": "The money goes to the giver", "either": "The money can go to either of you; ask for the gift card"}
        out.append("<h3>Ways to stay away from</h3><ul>" + "".join(
            f'<li><p>{e(words[r["to"]] + (" " + r["way"] if r["way"] and r["to"] == "giver" else ""))}'
            f'{", and the store tells them" if r["tells"] else ""}.</p>{cite(r)}</li>' for r in b["loud"]) + "</ul>")
    if b["read"]:
        out.append("<h3>What the store's page says</h3><dl>")
        for topic, label in rules.TOPICS.items():
            out.append(f"<dt>{e(label)}</dt>")
            for c in (c for c in b["claims"] if c["topic"] == topic):
                said = f'<p>{e(c["statement"])}</p>' if c["statement"] else ""
                doubt = f'<p>It can\'t be told from the sentence whether this covers the gift. {e(c["why"])}</p>' if c["covers"] == "unsure" else ""
                out.append(f"<dd>{said}{cite(c) if c['sentence'] else ''}{doubt}</dd>")
            if topic == "last_day" and b["other_goods"]:
                why = " ".join(dict.fromkeys(b["other_goods"]))
                n = len(b["other_goods"])
                out.append(f'<dd><p>{n} more {"sentence gives a day" if n == 1 else "sentences give days"} for other goods. {e(why)}</p></dd>')
        out.append(f'</dl><p><small>Sentences picked by {e(b["reader"])}, then found again word for word in the page.</small></p>')
        if b["limited"]:
            out.append(f'<p>{e(b["limited"])} Until then word patterns pick the sentences.</p>')
    else:
        why = "".join(f'<li><a href="{e(u["url"])}" rel="nofollow">{e(u["url"])}</a>: {e(u["why"])}</li>' for u in b["unread"])
        out.append(f"<p>This Sprite could not read the store's page.</p><ul>{why}</ul>")
        if b["earlier"]:
            c = b["earlier"]
            out.append(f'<h3>An earlier capture</h3><p>Copied from the <a href="{e(c["url"])}" rel="nofollow">store\'s page</a> on '
                       f'<time datetime="{e(c["captured"])}">{e(c["captured"])}</time>, on another machine. The page may have '
                       "changed since.</p>" + "".join(f"<blockquote><p>{e(x)}</p></blockquote>" for x in c["sentences"]))
    if b["accounts"]:
        out.append("<h3>What people report</h3><p>One person's account each. None of these is the store's rule.</p><ul>"
                   + "".join(f"<li>{account(a)}</li>" for a in b["accounts"]) + "</ul>")
    return "".join(out)


def account(a):
    points = f', {a["points"]} point{"" if a["points"] == 1 else "s"}' if a["points"] is not None else ""
    return (f'<blockquote cite="{e(a["url"])}"><p>{e(a["quote"])}</p></blockquote><p><a href="{e(a["url"])}" rel="nofollow">'
            f'{e(a["where"])}</a>{", " + e(a["date"]) if a["date"] else ""}{points} when read on {e(a["seen"])}</p>')


def gift(g, s, message=""):
    here, b, on = f'/gift/{g["id"]}', g["way_back"], g["way_on"]
    seen = ", ".join(p["name"] for p in g["present"]) or "nobody recorded"
    last = ""
    if g["last_day"]:
        found = (b or {}).get("last_day") or {}
        last = f'<p id="last-day">Last day: <time datetime="{e(g["last_day"]["day"])}">{e(g["last_day"]["day"])}</time>'
        if g["last_day"]["from"] == "store" and found.get("sha256"):
            last += f'. It is {e(found["how"])}. {e(found["why"])}</p>{cite(found)}'
        else:
            last += ", as you told it.</p>"
    out = [f'<h1>{e(g["item"])}</h1>', f'<p role="status">{e(message)}</p>' if message else "",
           f'<p>From {e(g["giver"]["name"])}, received {e(g["received"])}{", bought " + e(g["bought"]) if g["bought"] else ""}, {e(g["store"] or "store unknown")}. Saw it opened: {e(seen)}.</p>',
           f'<p>You said: <q>{e(g["said"])}</q></p>' if g["said"] else "",
           f"<p>Where it stands: {e(_where(g))}.</p>", last,
           f'<p>It will wake on {e(g["wake"]["at"])} for this.</p>' if g["wake"] else "",
           f'<section id="back"><h2>The way back to the store</h2>{way_back(b, g)}</section>']
    if on:
        out.append('<section id="on"><h2>Someone who would like it</h2>')
        if on["people"]:
            out.append("<ol>")
            for p in on["people"]:
                o = p["occasion"]
                when = f'{o["name"]}, {o["date"]}' if o else "no occasion recorded"
                act = form(f"{here}/plan", f'<input type="hidden" name="person" value="{p["id"]}">'
                           + ("" if o else '<p><label>Day <input type="date" name="day" required></label></p>'),
                           f'Plan it for {p["name"]}') if g["open"] else ""
                out.append(f'<li><p>{e(p["name"])}: likes {e(p["likes"])}. {e(when)}. {e(p["why"])}</p>{act}</li>')
            out.append("</ol>")
        else:
            out.append("<p>Nobody in the ledger is clear of the giver.</p>")
        out.append(f'<p><small>Order from: {e(on["how"])}.</small></p>')
        if on["refused"]:
            out.append("<h3>Refused</h3><ul>" + "".join(
                f'<li>{e(r["name"])}: {e(" ".join(r["why"]))}</li>' for r in on["refused"]) + "</ul>")
        out.append("<h3>Before it leaves the house</h3><ul>" + "".join(
            f'<li><p>{e(r["about"])}</p>{account(r)}</li>' for r in on["reminders"]) + "</ul></section>")
    note = g["thank_you"]
    out.append('<section id="thanks"><h2>The thank-you note</h2>' + (f'<p>{e(note["note"])}</p>' if note else "<p>No draft yet.</p>")
               + form(f"{here}/thanks", '<p><label>What you liked about it <input name="said" maxlength="400"></label></p>', "Draft it")
               + "</section>")
    if g["open"]:
        people = [p for p in s["people"] if p["id"] != g["giver"]["id"]]
        out.append('<section id="decide"><h2>Decide</h2>'
                   + form(f"{here}/work", "", "Work it out again")
                   + form(f"{here}/day", '<p><label>Last day, if you know better <input type="date" name="day" required></label></p>', "Set the last day")
                   + form(f"{here}/decide", '<input type="hidden" name="state" value="returned">', "I returned it")
                   + form(f"{here}/decide", '<input type="hidden" name="state" value="kept">', "I'm keeping it")
                   + form(f"{here}/give", f'<p><label>Given to <select name="person" required>{options(people, "choose")}</select></label></p>'
                          '<p><label><input type="checkbox" name="already" value="1"> It has already happened</label></p>', "I gave it away")
                   + form(f"{here}/file", '<p><label>Photo or paperwork <input type="file" name="file" accept="image/*,application/pdf" required></label></p>',
                          "Keep it with the gift", ' enctype="multipart/form-data"') + "</section>")
    if g["files"]:
        out.append("<h2>Files</h2><ul>" + "".join(f'<li>{e(f["name"])}, kept on {e(f["place"])}</li>' for f in g["files"]) + "</ul>")
    out.append("<section><h2>History</h2><ol>" + "".join(
        f'<li><time datetime="{e(h["at"])}">{e(h["at"])}</time> {e(h["kind"])}: {e(_event(h["body"]))}</li>' for h in g["history"]) + "</ol></section>")
    return shell(g["item"], "".join(out))


def _event(body):
    return "; ".join(f"{k.replace('_', ' ')} {' '.join(v) if isinstance(v, list) else v}" for k, v in body.items() if v)


def people(s):
    rows = "".join(
        f'<tr><th scope="row">{e(p["name"])}</th><td>{e(", ".join(p["circles"]) or "none recorded")}</td><td>{e(p["likes"])}</td>'
        f'<td>{e(", ".join(o["name"] + " " + o["date"] for o in p["occasions"]))}</td></tr>' for p in s["people"])
    return shell("People", f"""<h1>People</h1><table><thead><tr><th scope="col">Name</th><th scope="col">Circles</th>
<th scope="col">Likes</th><th scope="col">Occasions</th></tr></thead><tbody>{rows}</tbody></table>
<h2>Add a person, or something new about one</h2>""" + form("/person", """
<p><label>Name <input name="name" required maxlength="60"></label></p><p><label>Circles <input name="circles" maxlength="120"></label></p>
<p><label>Likes <input name="likes" maxlength="160"></label></p><p><label>Occasion <input name="occasion" maxlength="60"></label>
<label>on <input type="date" name="date"></label></p>""", "Save"))


def ask(question="", hits=None, problem=""):
    out = [f"""<h1>Ask the stores</h1><form action="/ask"><p><label for="q">Your question</label><br>
<input id="q" name="q" size="60" maxlength="200" required value="{e(question)}"></p><p><button>Ask</button></p></form>"""]
    if problem:
        out.append(f'<p role="alert">{e(problem)}</p>')
    if hits is not None and not problem:
        out.append("<ol>" + "".join(f'<li><p>{e(h["store"])}</p>{cite(h)}</li>' for h in hits) + "</ol>"
                   if hits else "<p>No store sentence is on file yet.</p>")
        among = hits[0].get("among") if hits else None
        if among:  # there is none when the plain search by meaning answered
            out.append(f"<p><small>{order_from(among)}</small></p>")
    return shell("Ask the stores", "".join(out))


def order_from(among):
    how = ("hybrid search and search by meaning, then Pinecone's hosted reranker," if among.get("hybrid")
           else "search by meaning, then Pinecone's hosted reranker," if among.get("reranked") else "hybrid search (meaning and exact words)")
    whose = "1 store's own pages" if among["stores"] == 1 else f'{among["stores"]} stores\' own pages'
    return f'Order from: Pinecone, {how} over {among["sentences"]} sentence{"" if among["sentences"] == 1 else "s"} from {whose}.'


def problem(title, text):
    return shell(title, f'<h1>{e(title)}</h1><p role="alert">{e(text)}</p><p><a href="/">Back to the gifts</a></p>')
