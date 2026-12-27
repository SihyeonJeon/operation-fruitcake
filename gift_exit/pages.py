"""Fetches a store's own page and turns its bytes into sentences.

A sentence only counts as the store's when `Page.find` locates it in the bytes that
were fetched. Whitespace, HTML escapes and curly quotes are evened out before the
comparison; words and numbers are not."""
import hashlib
import html
import json
import re
import subprocess
from dataclasses import dataclass, field, replace
from html.parser import HTMLParser

from . import config
from .records import stamp

BLOCKS = {"p", "div", "li", "ul", "ol", "td", "th", "tr", "table", "section", "article", "header", "footer",
          "main", "nav", "aside", "form", "button", "option", "select", "summary", "details", "dt", "dd", "title",
          "h1", "h2", "h3", "h4", "h5", "h6", "label", "figure", "figcaption", "blockquote", "hr"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6", "summary", "dt"}
JSON_STRING = re.compile(r'"((?:[^"\\]|\\.)*)"', re.S)
SENTENCE_END = re.compile(r"(?<!\bJan\.)(?<!\bFeb\.)(?<!\bMar\.)(?<!\bApr\.)(?<!\bAug\.)(?<!\bSep\.)(?<!\bOct\.)(?<!\bNov\.)"
                          r"(?<!\bDec\.)(?<!\bNo\.)(?<=[.!?])[\"”’')\]]*\s+(?=[\"“(\[]?[A-Z0-9])")
QUOTES = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "\u00a0": " ", "\u200b": "", "\u202f": " "})


def even(text):
    return re.sub(r"\s+", " ", html.unescape(text).translate(QUOTES)).strip()


@dataclass(frozen=True)
class Block:
    """One run of text on the page. `pieces` are the parts the markup kept apart, in order: a
    bold label and the words after its line break become one block here. `data` marks text that
    sat as JSON inside a script."""
    text: str
    heading: str
    pieces: tuple = field(default=(), compare=False)
    data: bool = field(default=False, compare=False)


@dataclass(frozen=True)
class Sentence:
    text: str
    heading: str
    before: str = field(default="", compare=False)  # the sentence ahead of it in the same block


class _Blocks(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.scripts, self.buf = [], [], []
        self.heading, self.in_heading, self.skip = "", 0, None

    def flush(self):
        text = even("".join(self.buf))
        pieces = tuple(p for p in map(even, self.buf) if p)
        self.buf = []
        if text:
            if self.in_heading:
                self.heading = text
            self.blocks.append(Block(text, "" if self.in_heading else self.heading, pieces))

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"):
            self.skip = self.skip or tag
        elif tag == "br":
            self.buf.append(" ")
        elif tag in BLOCKS:
            self.flush()
            self.in_heading += tag in HEADINGS

    def handle_endtag(self, tag):
        if tag == self.skip:
            self.skip = None
        elif tag in BLOCKS:
            self.flush()
            if tag in HEADINGS and self.in_heading:
                self.in_heading -= 1

    def handle_data(self, data):
        if self.skip == "script":
            self.scripts.append(data)
        elif not self.skip:
            self.buf.append(data)


def _blocks(markup, depth=0):
    parser = _Blocks()
    parser.feed(markup)
    parser.close()
    parser.flush()
    found = parser.blocks
    if depth < 3:
        for script in parser.scripts:
            found += _from_json("".join(script), depth + 1)
    return found


def _from_json(source, depth):
    """Text a page keeps as JSON inside its scripts, where many help pages put their answers."""
    try:
        return _walk(json.loads(source, strict=False), "", depth)
    except ValueError:
        pass
    found = []
    for match in JSON_STRING.finditer(source):
        try:
            found += _string(json.loads(f'"{match.group(1)}"', strict=False), "", depth)
        except ValueError:
            continue
    return found


def _string(text, heading, depth):
    if len(text) < 20 or " " not in text:
        return []
    if depth < 3 and re.search(r'"\s*:\s*["{\[]', text):
        return _from_json(text, depth + 1)
    if re.search(r"</?[a-z]", text):
        return [replace(b, heading=b.heading or heading, data=True) for b in _blocks(text, 3)]
    text = even(text)
    return [Block(text, heading, (text,), True)]


def _walk(node, heading, depth):
    """A question and its answer sit side by side in one object, so the question becomes the heading."""
    if isinstance(node, str):
        return _string(node, heading, depth)
    if isinstance(node, list):
        return [b for item in node for b in _walk(item, heading, depth)]
    if not isinstance(node, dict):
        return []
    for name in ("question", "title", "heading", "headline", "name"):
        value = node.get(name)
        if isinstance(value, dict):
            value = value.get("value") or value.get("text")
        if isinstance(value, str) and " " in value.strip() and len(value) < 200:
            heading = even(value)
            break
    return [b for item in node.values() for b in _walk(item, heading, depth)]


class Page:
    def __init__(self, store, url, fetched, body):
        self.store, self.url, self.fetched = store, url, fetched
        self.sha256 = hashlib.sha256(body).hexdigest()
        self.blocks = list(dict.fromkeys(_blocks(body.decode("utf-8", "replace"))))
        found = []
        for block in self.blocks:
            before = ""
            for part in SENTENCE_END.split(block.text):
                part = part.strip()
                if len(part) > 1:
                    found.append(Sentence(part, block.heading, before))
                    before = part
        self.sentences = list(dict.fromkeys(found))

    def find(self, quoted):
        """The page's full sentence holding `quoted`, or None. A part of a sentence comes back
        as the whole, so a clipped "will not" can't slip through."""
        want = even(quoted)
        if len(want) < 15 or " " not in want:
            return None
        edge = re.compile(r"(?<!\w)" + re.escape(want) + r"(?!\w)", re.I)
        for sentence in self.sentences:
            if edge.search(sentence.text):
                return sentence.text
        for text in (b.text for b in self.blocks):  # a quotation that runs over several sentences
            hit = edge.search(text)
            if hit:
                parts, at, kept = SENTENCE_END.split(text), 0, []
                for part in parts:
                    start = text.index(part, at)
                    at = start + len(part)
                    if start < hit.end() and at > hit.start():
                        kept.append(part.strip())
                return " ".join(kept)
        return None

    def place(self, quoted):
        """Where a quotation stands: the page's sentence, the blocks that hold it and the pieces
        of markup it was put together from. None when the page doesn't have it."""
        sentence = self.find(quoted)
        holding = [i for i, b in enumerate(self.blocks) if sentence and sentence in b.text]
        if not holding:
            return None
        block = self.blocks[holding[0]]
        start, at, pieces = block.text.index(sentence), 0, []
        for piece in block.pieces:
            here = block.text.find(piece, at)
            if here < 0:
                continue
            at = here + len(piece)
            cut = piece[max(0, start - here):max(0, start + len(sentence) - here)].strip()
            if cut and re.search(r"\w", cut):
                pieces.append(cut)
        return {"sentence": sentence, "blocks": holding, "heading": block.heading, "pieces": pieces, "data": block.data}

    def excerpt(self, place, around=300):
        """The sentence's surroundings: up to `around` characters on each side of its first place, cut between
        words. Returns (text before, text after, cut before, cut after); blocks are kept apart by line breaks."""
        i = place["blocks"][0]
        ahead, _, behind = self.blocks[i].text.partition(place["sentence"])
        before = "\n".join([b.text for b in self.blocks[max(0, i - around):i]] + [ahead])
        after = "\n".join([behind] + [b.text for b in self.blocks[i + 1:i + 1 + around]])
        cut_before, cut_after = len(before) > around, len(after) > around
        if cut_before:
            whole = before[-around - 1].isspace()
            before = before[-around:] if whole else re.sub(r"^\S*", "", before[-around:])
        if cut_after:
            whole = after[around].isspace()
            after = after[:around] if whole else re.sub(r"\S*$", "", after[:around])
        return before, after, cut_before, cut_after


def fetch(url, run=subprocess.run):
    """(status, bytes, error). One plain request; a store that refuses it is left alone."""
    got = run(["curl", "-sSL", "--compressed", "--max-time", "20", "--max-filesize", "6000000", "--proto", "=https", "--proto-redir", "=https",
               "-A", config.USER_AGENT, "-H", "Accept: text/html,application/xhtml+xml",
               "-H", "Accept-Language: en-US,en;q=0.9", "-w", "\n%{http_code}", "--", url], capture_output=True)
    body, _, code = got.stdout.rpartition(b"\n")
    status = int(code or 0)
    return status, body, got.stderr.decode(errors="replace").strip()[:200] if got.returncode else ""


class Library:
    """Fetched pages, kept as the bytes that arrived, so every quotation can be checked again."""

    def __init__(self, records, fetcher=fetch):
        self.records, self.fetcher = records, fetcher
        self.folder = config.DATA / "pages"
        self.cache = {}

    def get(self, store, url, max_age_hours=config.PAGE_MAX_AGE_HOURS):
        """A Page, or None with the reason stored when the store's page could not be read."""
        row = self.records.one("select * from pages where url=? and fetched > ?", url,
                               stamp(_ago(max_age_hours)))
        if not row:
            status, body, error = self.fetcher(url)
            digest = hashlib.sha256(body).hexdigest()
            if status == 200 and body:
                self.folder.mkdir(parents=True, exist_ok=True)
                (self.folder / f"{digest}.html").write_bytes(body)
            else:
                digest = None
                error = error or f"The store answered {status}."
            row = {"url": url, "store": store, "fetched": stamp(), "status": status, "sha256": digest, "error": error}
            with self.records.write() as db:
                db.execute("insert or replace into pages(url,store,fetched,status,sha256,error)"
                           " values(:url,:store,:fetched,:status,:sha256,:error)", row)
                if digest:
                    db.execute("insert or ignore into fetches(sha256,fetched,url,store) values(:sha256,:fetched,:url,:store)", row)
            self.prune()
        return self.load(row)

    def load(self, row):
        if not row or not row["sha256"]:
            return None
        name = (row["sha256"], row["fetched"])
        if name not in self.cache:
            body = (self.folder / f"{row['sha256']}.html").read_bytes()
            if hashlib.sha256(body).hexdigest() != row["sha256"]:
                return None
            self.cache[name] = Page(row["store"], row["url"], row["fetched"], body)
        return self.cache[name]

    def read(self, digest):
        """A page by the hash of its bytes, with every time those bytes were fetched."""
        rows = self.records.rows("select * from fetches where sha256=? order by fetched desc", digest)
        try:
            return (self.load(rows[0]), [r["fetched"] for r in rows]) if rows else (None, [])
        except FileNotFoundError:
            return None, []

    def bytes(self, digest):
        return (self.folder / f"{digest}.html").read_bytes()

    def prune(self):
        """Drops saved bytes that no page row and no sentence on show refers to."""
        keep = {r["sha256"] for r in self.records.rows("select sha256 from pages")} | self.records.shown_pages()
        for (digest,) in {(r["sha256"],) for r in self.records.rows("select sha256 from fetches")}:
            if digest not in keep:
                (self.folder / f"{digest}.html").unlink(missing_ok=True)
                with self.records.write() as db:
                    db.execute("delete from fetches where sha256=?", (digest,))
        self.cache = {name: page for name, page in self.cache.items() if name[0] in keep}

    def saved(self, url):
        return self.load(self.records.one("select * from pages where url=?", url))

    def why_not(self, url):
        row = self.records.one("select * from pages where url=?", url)
        return row["error"] if row else ""


def _ago(hours):
    import datetime as dt
    from .records import now
    return now() - dt.timedelta(hours=hours)
