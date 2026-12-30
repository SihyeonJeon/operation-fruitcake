"""The service: plain pages, the actions behind their buttons, and the state as JSON."""
import gzip
import json
import re
import sys
import threading
import time
import urllib.parse
from contextlib import nullcontext
from email.parser import BytesParser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import config, frame_a, messages, page, seed, sweater, view
from .agent import REFUSALS, Agent, Refused
from .gateway import Busy, GatewayError
from .limits import LimitReached
from .records import stamp

AGENT = None
WRITING = threading.Lock()


class WarmUp:
    """Two small calls through the gateway when a request arrives after a pause, beside the answer to that request: the
    list of indexes, then one search of the index. The gateway holds other calls back until they have finished.

    After ten minutes of sleep the list answered in 0.1 s and the first call to the index then waited 15 s and answered
    502; one sent 3 s after it was answered when those 15 s were over, and later ones in under a second (2026-12-30,
    two runs). So the first call to the index goes out here, when the visitor arrives, and not inside their first search."""

    PAUSE = 60
    VERSION = {"x-pinecone-api-version": "2025-10"}

    def __init__(self):
        self.lock, self.last, self.running = threading.Lock(), None, False

    def arrived(self):
        with self.lock:
            at = time.time()
            idle, self.last = None if self.last is None else at - self.last, at
            if self.running or (idle is not None and idle <= self.PAUSE):
                return
            self.running = True
            thread = threading.Thread(target=self.run, args=(idle,), daemon=True)
            AGENT.gateway.warming(thread)
        thread.start()

    def run(self, idle):
        try:
            AGENT.gateway.call("pinecone", "GET", "indexes", headers=self.VERSION)
            AGENT.gateway.call("pinecone", "POST", f"indexes/{config.PINECONE_INDEX}/records/namespaces/people/search",
                               {"query": {"inputs": {"text": "a present"}, "top_k": 1}}, headers=self.VERSION)
            outcome = "ok"
        except Exception as error:
            outcome = type(error).__name__
        finally:
            with self.lock:
                self.running = False
        when = "at start" if idle is None else f"after {int(idle)} s idle"
        print(f"gateway: warm-up {when}: {outcome}", file=sys.stderr, flush=True)


WARM_UP = WarmUp()


class Handler(BaseHTTPRequestHandler):
    server_version = "gift-exit"
    timeout = 60

    def parse_request(self):
        """Every request passes here once, whatever its method and address."""
        read = super().parse_request()
        if read:
            WARM_UP.arrived()
        return read

    def reply(self, status, body, kind="text/html; charset=utf-8", **headers):
        body = body if isinstance(body, bytes) else body.encode()
        self.send_response(status)
        for name, value in {"Content-Type": kind, "Content-Length": len(body), "X-Content-Type-Options": "nosniff",
                            "Content-Security-Policy": "default-src 'self'; script-src 'none'; frame-ancestors 'none'",
                            "Cache-Control": "no-store", **headers}.items():
            self.send_header(name.replace("_", "-"), str(value))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def packed(self, body, kind="text/html; charset=utf-8", status=200, **headers):
        """The same, compressed for a browser that takes it. Fonts are compressed already."""
        if not kind.startswith("font/"):
            headers["Vary"] = "Accept-Encoding"
            if "gzip" in self.headers.get("Accept-Encoding", ""):
                body, headers["Content-Encoding"] = gzip.compress(body, 6), "gzip"
        self.reply(status, body, kind, **headers)

    def show(self, name, *args, status=200, **more):
        """One page in the look the settings name. Both files have a function for each page."""
        if config.LOOK == "plain":
            return self.reply(status, getattr(page, name)(*args, **more))
        host = self.headers.get("Host", "").partition(":")[0]
        here = AGENT.model.name if AGENT and AGENT.model.on_sprite() else ""
        self.packed(frame_a.render(host, *getattr(frame_a, name)(*args, **more), local_model=here).encode(), status=status)

    def log_message(self, form, *args):
        pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        asked = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        if url.path == "/health":
            return self.reply(200, '{"ok":true}', "application/json")
        if url.path == "/a":  # where this look stood before it was the site
            return self.reply(302, "", Location="/")
        found = frame_a.file(url.path)
        if found:
            return self.packed(*found, **{"Cache-Control": "public, max-age=3600"})
        if WRITING.acquire(blocking=False):  # a page doesn't wait for someone else's request to finish
            try:
                if AGENT.waker.run_due():
                    AGENT.waker.sync()
            finally:
                WRITING.release()
        said = asked.get("said", "")[:messages.LONGEST]
        plain = config.LOOK == "plain"  # shows the text as it came
        heard = lambda place, gift=None: said if plain else messages.known(AGENT, said, place, gift)
        if url.path == "/":
            return self.show("home", view.state(AGENT), heard("home"), offer_form=asked.get("form") == "typed")
        if url.path == "/sweater":
            if plain:
                return self.packed(sweater.show(view.state(AGENT)).encode())
            return self.show("sweater", view.state(AGENT))
        if url.path == "/sweater.css":
            return self.reply(200, sweater.STYLE, "text/css; charset=utf-8")
        if url.path == "/state.json":
            return self.reply(200, json.dumps(view.state(AGENT, full=True), ensure_ascii=False, indent=1), "application/json; charset=utf-8")
        if url.path == "/people":
            return self.show("people", view.state(AGENT), **({} if plain else {"message": heard("people")}))
        if url.path == "/ask":
            question = asked.get("q", "").strip()[:200]
            if not question:
                return self.show("ask")
            try:
                return self.show("ask", question, [{**h, "on_show": view.on_show(AGENT, h["sha256"], h["sentence"])}
                                                   for h in AGENT.ask_stores(question)])
            except GatewayError:
                return self.show("ask", question, status=502, problem="The search did not answer. Try once more in a minute.")
        if url.path == "/evidence.txt":
            lines = ["\t".join((str(s["gift"]), s["store"], s["sha256"], s["fetched"], s["url"], s["sentence"])) for s in view.sentences(AGENT)]
            return self.reply(200, "\n".join(lines) + "\n", "text/plain; charset=utf-8")
        found = re.fullmatch(r"/photo/([0-9a-f]{32})", url.path)
        draft = AGENT.draft(found.group(1)) if found else None
        if draft:
            return self.show("photo", draft, view.state(AGENT), heard("photo"))
        found = re.fullmatch(r"/evidence/([0-9a-f]{64})", url.path)
        if found:
            return self.evidence(found.group(1), asked.get("q", ""))
        found = re.fullmatch(r"/gift/(\d{1,9})", url.path)
        if found:
            state = view.state(AGENT, full=True)
            row = next((g for g in state["gifts"] if g["id"] == int(found.group(1))), None)
            if row:
                return self.show("gift", row, state, heard("gift", AGENT.records.gift(row["id"])))
        self.show("problem", "Not here", "There is nothing at this address.", status=404)

    def evidence(self, digest, quoted):
        """The lines around a sentence the agent shows now. Nothing else of a store's page is given out."""
        if view.on_show(AGENT, digest, quoted):
            saved, times = AGENT.library.read(digest)
            place = saved.place(quoted) if saved else None
            if place:
                return self.show("evidence", saved, times, len(AGENT.library.bytes(digest)), place)
        self.show("problem", "Not here", "The agent isn't showing that sentence from that page now.", status=404)

    def fields(self):
        """Form fields as text; an uploaded file as (name, type, bytes)."""
        try:
            size = int(self.headers.get("Content-Length", 0))
        except ValueError:
            size = -1
        kind = self.headers.get("Content-Type", "")
        limit, large = (config.MAX_UPLOAD, "large file") if kind.startswith("multipart/form-data") else (config.MAX_FORM, "large form")
        if not 0 <= size <= limit:
            self.close_connection = True
            raise Refused(REFUSALS[large])
        body = self.rfile.read(size)
        if not kind.startswith("multipart/form-data"):
            return {k: v[0].strip() for k, v in urllib.parse.parse_qs(body.decode("utf-8", "replace")).items()}
        message = BytesParser(policy=HTTP).parsebytes(b"Content-Type: " + kind.encode() + b"\r\n\r\n" + body)
        out = {}
        for part in message.iter_parts() if message.is_multipart() else []:
            name, file = part.get_param("name", header="content-disposition"), part.get_filename()
            data = part.get_payload(decode=True) or b""
            out[name] = (file, part.get_content_type(), data) if file is not None else data.decode("utf-8", "replace").strip()
        return out

    def do_POST(self):
        origin = self.headers.get("Origin")
        if origin and origin != "null" and urllib.parse.urlsplit(origin).netloc != self.headers.get("Host"):
            return self.show("problem", "No", "This form came from another site.", status=403)
        path = urllib.parse.urlsplit(self.path).path
        found = re.fullmatch(r"/gift/(\d{1,9})/(work|day|decide|plan|give|thanks|file)", path)
        read = re.fullmatch(r"/photo/([0-9a-f]{32})/add", path)
        back = f"/gift/{found.group(1)}" if found else f"/photo/{read.group(1)}" if read and AGENT.draft(read.group(1)) else "/"
        more = {"form": "typed"} if path == "/photo" else {}
        try:
            fields = self.fields()
            # Someone whose form needs the model on this Sprite hears that it is busy before waiting for the ledger.
            asks = path in ("/note", "/photo") or bool(found and found.group(2) == "thanks")
            with AGENT.model.turn() if asks else nullcontext(), WRITING:
                back, said = self.act(path, fields, found, read) or (back, "")
        except Refused as no:
            messages.remember(str(no))
            return self.go(back, str(no), **more)
        except (LimitReached, Busy) as full:
            return self.go(back, str(full), **more)
        except GatewayError:
            return self.go(back, REFUSALS["no answer"], **more)
        except Exception as error:
            print(stamp(), path, repr(error), flush=True)
            return self.show("problem", "That failed", "Something broke on this side. What was saved before that is still there.", status=500)
        self.go(back, said)

    def go(self, back, said, **more):
        self.reply(303, "", Location=(back.partition("#")[0] if said else back) + ("?" + urllib.parse.urlencode({"said": said, **more}) if said else ""))

    def act(self, path, f, found, read=None):
        """Runs one action; returns (where to go next, what to say there)."""
        text = lambda name: f.get(name) if isinstance(f.get(name), str) else ""
        number = lambda name: int(text(name)) if text(name).isascii() and text(name).isdigit() else 0
        upload = lambda name: f[name] if isinstance(f.get(name), tuple) and f[name][2] else None
        if path == "/note":
            return self.added(AGENT.read_note(text("note")[:2000]))
        if path == "/memo":
            memo = upload("memo")
            if not memo or not memo[1].startswith("audio/"):
                raise Refused(REFUSALS["not sound"])
            return self.added(AGENT.read_note(AGENT.hear(memo[2], memo[1])[:4000], heard=True))
        if path == "/photo":
            photo = upload("photo")
            if not photo:
                raise Refused(REFUSALS["no photo"])
            return f"/photo/{AGENT.read_photo(photo[2], photo[1], photo[0], text('note')[:160])}", ""
        if read:
            ids = AGENT.add_from_photo(read.group(1), number("n"), {"name": text("giver"), "circles": text("circles").split(",")}, {
                "item": text("item"), "giver": text("giver"), "store": text("store"), "received": text("received"),
                "bought": text("bought"), "present": text("present").split(","), "said": text("said")})
            there = self.added(ids)
            return (f"/photo/{read.group(1)}", messages.MORE) if AGENT.draft(read.group(1)) else there
        if path == "/gift":
            return self.added(AGENT.file({
                "people": [{"name": text("giver"), "circles": text("circles").split(",")}],
                "gifts": [{"item": text("item"), "giver": text("giver"), "store": text("store"), "received": text("received"),
                           "present": text("present").split(","), "said": text("said")}]}))
        if path == "/person":
            id = AGENT.add_person(text("name"), text("circles").split(","), text("likes"), text("occasion"), text("date"))
            return "/people", self.done(messages.saved(AGENT.records.person(id)["name"]))
        if path == "/reset":
            seed.plant(AGENT)
            return "/", messages.RESET
        if not found:
            raise Refused(REFUSALS["no address"])
        id, action = int(found.group(1)), found.group(2)
        here, problem, said = f"/gift/{id}", "", lambda g: ""
        if action == "work":
            problem, said = AGENT.work_out(id), lambda g: messages.CHECKED
        elif action == "day":
            problem, said = AGENT.set_last_day(id, text("day")), messages.last_day
        elif action == "decide":
            if text("state") not in ("returned", "kept"):
                raise Refused(REFUSALS["not a choice"])
            problem, said = AGENT.decide(id, text("state")), messages.decided
        elif action == "plan":
            problem = AGENT.plan(id, number("person"), text("day"))
            said = lambda g: messages.planned(g, AGENT.records.person(g["planned_for"])["name"])
        elif action == "give":
            problem = AGENT.give(id, number("person"), already=text("already") == "1")
            said = lambda g: messages.decided(g, AGENT.records.person(g["passed_to"])["name"])
        elif action == "thanks":
            AGENT.thank(id, text("said"))
        elif action == "file":
            file = upload("file")
            if not file or not re.match(r"image/|application/pdf$", file[1]):
                raise Refused(REFUSALS["not a file"])
            AGENT.keep_file(id, "photo" if file[1].startswith("image/") else "paperwork", file[0], file[2], file[1])
            return here, messages.KEPT
        return here, self.unscheduled(problem) if problem else self.done(said(AGENT.records.gift(id)))

    @staticmethod
    def done(text):
        """A confirmation. The plain pages never had these."""
        return "" if config.LOOK == "plain" else text

    @staticmethod
    def unscheduled(problem):
        text = messages.UNSCHEDULED + problem
        messages.remember(text)
        return text

    def added(self, ids):
        problems = [p for p in map(AGENT.work_out, ids) if p]
        there = f"/gift/{ids[0]}" if len(ids) == 1 else "/#gifts"
        return there, self.done(self.unscheduled(problems[0]) if problems else messages.opened(len(ids)))


class Server(ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = True


def main():
    global AGENT
    AGENT = Agent()
    AGENT.waker.sync()
    server = Server(("0.0.0.0", config.PORT), Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
