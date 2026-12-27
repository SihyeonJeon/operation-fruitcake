"""The store rule. Whatever is said about a store stands on a sentence found in that store's
own page. A reader (a model, or the word patterns below) proposes; `check` decides."""
import calendar
import datetime as dt
import json
import re
from dataclasses import asdict, dataclass

from . import goods
from .pages import even

SILENT = "The store's page does not say."
OTHER_GOODS = "The last days found on the store's page are for other goods."
TOPICS = {
    "money": "Who gets the money, and in what form",
    "told": "Whether the giver is told",
    "proof": "What you need to bring",
    "last_day": "The last day",
}

DATA = __import__("pathlib").Path(__file__).parent / "data"
STORES = json.loads((DATA / "stores.json").read_text())
CAPTURES = {c["store"]: c for c in json.loads((DATA / "captures.json").read_text())}
ACCOUNTS = json.loads((DATA / "accounts.json").read_text())


def store_named(text):
    """The listed store this text means, or ''."""
    return next((s for s in STORES if short(s) == short(text)), "")


def short(store):
    return re.sub(r"[^a-z0-9]", "", store.casefold())


def stores_in(text, among):
    """The stores out of `among` that a question names, however it writes the apostrophe or the "&"."""
    found = []
    for store in among:
        name = re.escape(store).replace("'", "['\u2019]?").replace("\\ ", r"\s*").replace(r"\&", r"\s*(?:&|and)\s*")
        if re.search(rf"(?<!\w){name}(?!\w)", text, re.I):
            found.append(store)
    return found


@dataclass
class Claim:
    topic: str
    statement: str
    sentence: str = ""
    url: str = ""
    fetched: str = ""
    sha256: str = ""
    covers: str = ""  # last_day only: whether the sentence speaks of this gift, and why
    why: str = ""


def check(claims, pages):
    """Keeps a claim only with a sentence from the fetched pages, and shows the page's wording of it."""
    kept = []
    for claim in claims:
        if claim.topic not in TOPICS:
            continue
        for page in pages:
            found = page.find(claim.sentence) if claim.sentence else None
            if found:
                numbers = set(re.findall(r"\d+", even(claim.statement)))
                loose = numbers - set(re.findall(r"\d+", found))
                kept.append(Claim(claim.topic, "" if loose else claim.statement, found, page.url, page.fetched, page.sha256))
                break
    for topic in TOPICS:
        if not any(c.topic == topic for c in kept):
            kept.append(Claim(topic, SILENT))
    order = list(TOPICS)
    seen, result = set(), []
    for claim in sorted(kept, key=lambda c: order.index(c.topic)):
        if (claim.topic, claim.sentence) not in seen:
            seen.add((claim.topic, claim.sentence))
            result.append(claim)
    return result


# --- reading without a model

GIVER = r"(?:gift |original )?(?:purchaser|giver|sender|gifter|buyer)"
CARD = r"\be?-?gift ?cards?\b"
FORM = (r"gift ?card|store credit|merchandise credit|mdse credit|form of a check|merchandise card|"
        r"exchanged for|original (?:form|method) of payment|refunded to")
PROOF = r"gift receipt|packing slip|proof of purchase|order number|registry number|confirmation email"
TELLS = r"\bnotif(?:y|ies|ied)\b|\binform(?:s|ed)?\b|\btells?\b|\btold\b|\balert(?:s|ed)?\b"
RETURN = r"return|refund|exchang|credit"
PAYS = r"refund|credited|credit on|exchang|receive|offer you|provide you|returned for"
MONTHS = {m[:3]: i for i, m in enumerate(calendar.month_name) if m}
DATE = r"\b(%s)[a-z]*\.? (\d{1,2})(?:st|nd|rd|th)?\b(?:,? (\d{4}))?" % "|".join(MONTHS)


def about_a_gift(sentence):
    words = re.sub(CARD, "", f"{sentence.heading} {sentence.text}", flags=re.I)
    return bool(re.search(r"\bgift", words, re.I)) and not re.search(r"free gift|promotional gift|bonus", words, re.I)


def read_by_pattern(pages):
    """Points at the sentences that speak to each topic. It adds no wording of its own."""
    claims, days = [], []
    for page in pages:
        for s in page.sentences:
            if s.text.endswith("?") or not 25 < len(s.text) < 420 or re.match(r"[a-z,;)]", s.text):
                continue
            has = lambda pattern: re.search(pattern, s.text, re.I)
            if about_a_gift(s) and has(RETURN):
                if has(FORM) and has(PAYS) or has(rf"(?:credit|refund)\w*[^.]*{GIVER}|{GIVER}[^.]*(?:credit|refund)\w*"):
                    claims.append(Claim("money", "", s.text))
                if has(rf"(?:{TELLS})[^.]*(?:{GIVER}|them)|{GIVER}[^.]*(?:{TELLS})"):
                    claims.append(Claim("told", "", s.text))
                if has(PROOF):
                    claims.append(Claim("proof", "", s.text))
            if (has(r"return|exchang") or about_a_gift(s) and has(r"refunded")) and windows(s.text) and not has(
                    r"may take|process|bank|initiat|label|QR code|price match|purchases? (?:made )?before"):
                days.append(s)
    dated = [s for s in days if any(w["day"] for w in windows(s.text))]
    plain = [s for s in days if s not in dated and (about_a_gift(s) or goods.GENERAL.search(s.text) or re.match(
        r"you can return|you have \d+|you may also return|for our .* we accept|if you're not", s.text, re.I))]
    claims += [Claim("last_day", "", whole(s)) for s in (dated + plain)[:12]]
    return claims


def whole(sentence):
    """A sentence about "it" is read with the one ahead of it, which says what "it" is."""
    if sentence.before and re.search(r"\b(?:return|exchange) (?:it|them)\b|^(?:these|this|those)\b", sentence.text, re.I):
        return f"{sentence.before} {sentence.text}"
    return sentence.text


def windows(text):
    """Return windows a sentence states: (last day or None, days or None, bought from, bought to)."""
    found = []
    dates = []
    for m in re.finditer(DATE, text):
        dates.append((m.start(), m.end(), m.group(1), int(m.group(2)), int(m.group(3)) if m.group(3) else None))
    ends = [d for d in dates if re.search(r"(?:through|until|by|before|up to|on or before)\s+(?:\w+day,? )?$", text[:d[0]], re.I)]
    span = re.search(r"%s\s*(?:and|to|through|-|\u2013)\s*%s" % (DATE, DATE), text)
    bought = None
    if span:
        bought = (span.group(1), int(span.group(2)), span.group(3)), (span.group(4), int(span.group(5)), span.group(6))
        ends = [d for d in ends if not span.start() <= d[0] < span.end()]
    for _, _, month, day, year in ends:
        found.append({"day": (month, day, year), "days": None, "bought": bought})
    if not found:
        for m in re.finditer(r"(?:within|up to|have|for)\s+(?:the first |a )?(\d{1,3})[- ]days?\b(?! of the event)", text, re.I):
            if re.search(r"business", text[m.end():m.end() + 12], re.I):
                continue
            found.append({"day": None, "days": int(m.group(1)), "bought": None})
    return found


def _date(parts, after):
    month, day, year = parts
    try:
        if year:
            return dt.date(int(year), MONTHS[month], day)
        first = dt.date(after.year, MONTHS[month], day)
        return first if first >= after else dt.date(after.year + 1, MONTHS[month], day)
    except ValueError:
        return None


def settle(claims, item, store, received, bought=None, chosen_by=""):
    """Finds the last day for this gift. Returns (claims, last day or None, sentences set aside).

    A sentence counts only when it covers the gift. One that names other goods is set aside, and
    one that plain words can't place stays in view, marked, when it would bring the day forward.
    A model's choice settles what plain words leave open; it can't bring back other goods. A date
    on the page goes before a count of days; between several, the earliest."""
    rest = [c for c in claims if c.topic != "last_day" or not c.sentence]
    asked = [c for c in claims if c.topic == "last_day" and c.sentence]
    sure, unsure, aside = [], [], []
    for c in asked:
        c.covers, c.why = goods.covers(c.sentence, item, store)
        if c.covers == "unsure" and chosen_by:
            c.covers, c.why = "yes", f"{chosen_by} picked it for this gift. {c.why}"
        ends = _ends(c.sentence, received, bought)
        (aside if c.covers == "no" else unsure if c.covers == "unsure" else sure).append((c, ends))
    options = [(day, how, dated, c) for c, ends in sure for day, how, dated in ends]
    best = min([o for o in options if o[2]] or options, key=lambda o: o[0], default=None)
    if best:
        shown = [c for c, ends in sure if any(day == best[0] and dated == best[2] for day, _, dated in ends)][:2]
        doubt = [c for c, ends in unsure if any(day < best[0] and (dated or not best[2]) for day, _, dated in ends)][:3]
    else:
        shown, doubt = [c for c, _ in sure[:2]], [c for c, ends in unsure if ends][:3]
    kept = rest + shown + doubt
    if asked and not shown + doubt:
        kept.append(Claim("last_day", OTHER_GOODS))
    return kept, {"day": best[0], "how": best[1], "claim": best[3]} if best else None, [c for c, _ in aside]


def _ends(sentence, received, bought):
    """The last days a sentence gives for a gift, as (date, how it was found, whether the page gives the date)."""
    found, first = [], bought or received
    for w in windows(sentence):
        if w["day"]:
            start = _date(w["bought"][0], dt.date(received.year, 1, 1)) if w["bought"] else None
            if start and start > first:
                continue
            end, how = _date(w["day"], received), "a date on the store's page"
        elif bought:
            end, how = bought + dt.timedelta(days=w["days"]), f"{w['days']} days counted from {bought.isoformat()}, the day it was bought"
        else:
            end = received + dt.timedelta(days=w["days"])
            how = (f"{w['days']} days counted from {received.isoformat()}, the day you got it. "
                   "Stores count from the purchase, so the real day can be earlier")
        if end and end >= received:
            found.append((end, how, bool(w["day"])))
    return found


# --- the route that leaves the giver out

def reaches(sentence):
    """What a sentence about the money sends to whom: 'giver', 'you', 'either' or ''."""
    giver = re.search(rf"{GIVER}|original (?:form|method) of payment", sentence, re.I)
    if re.search(r"if .*(?:incomplete|not clearly requested)", sentence, re.I):
        return "giver"
    you = re.search(rf"{CARD}|store credit|merchandise credit|merchandise card|check issued to the gift recipient|"
                    r"exchange", sentence, re.I)
    if giver and you:
        return "either"
    return "giver" if giver else "you" if you else ""


def way(sentence):
    text = re.sub(r"received by mail|store credit", "", sentence, flags=re.I)
    mail = re.search(r"\b(?:by|via|in the) mail\b|\bmailed?\b|\bship", text, re.I)
    shop = re.search(r"\bin[- ]store|\b(?:a|our|your|any|nearby|local)\b[^.]{0,30}\bstores?\b", text, re.I)
    return "by mail" if mail and not shop else "in the store" if shop and not mail else ""


def routes(claims):
    """Sentences about the money, sorted by whether the giver is in them."""
    quiet, loud = [], []
    told = {c.sentence for c in claims if c.topic == "told" and c.sentence}
    for c in claims:
        if c.topic != "money" or not c.sentence:
            continue
        to = reaches(c.sentence)
        row = {"way": way(c.sentence), "to": to, "tells": c.sentence in told, "sentence": c.sentence, "url": c.url,
               "fetched": c.fetched, "sha256": c.sha256}
        if to == "you" and not row["tells"]:
            quiet.append(row)
        elif to:
            loud.append(row)
    return quiet, loud


def as_dicts(claims):
    return [asdict(c) for c in claims]
