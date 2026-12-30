"""The outside services, each behind a small interface that calls the gateway."""
import base64
import datetime as dt
import hashlib
import json
import re
import sys
import threading
import time
import uuid
from contextlib import contextmanager

from . import config, rules, tasks
from .gateway import Busy, Gateway, GatewayError, NotConnected, http
from .records import now, stamp


class Memory:
    """Pinecone. Stores' sentences and people's likes, searched in the owner's words. The index
    embeds the text itself. People go in as an ID and what they like, without their names."""

    def __init__(self, gateway=None, index=config.PINECONE_INDEX):
        self.gateway, self.index = gateway or Gateway(), index
        self.ready = False

    def _call(self, method, path, body=None, **kw):
        return self.gateway.call("pinecone", method, path, body, headers={"x-pinecone-api-version": "2025-10"}, **kw)

    def prepare(self):
        if self.ready:
            return
        names = [i["name"] for i in self._call("GET", "indexes").get("indexes", [])]
        if self.index not in names:
            self._call("POST", "indexes/create-for-model", {
                "name": self.index, "cloud": "aws", "region": "us-east-1",
                "embed": {"model": "llama-text-embed-v2", "field_map": {"text": "chunk_text"}}})
            for _ in range(30):
                if self._call("GET", f"indexes/{self.index}").get("status", {}).get("ready"):
                    break
                time.sleep(1)
        self.ready = True

    def put(self, space, records):
        self.prepare()
        for start in range(0, len(records), 90):
            lines = "\n".join(json.dumps(r) for r in records[start:start + 90]).encode()
            self._call("POST", f"indexes/{self.index}/records/namespaces/{space}/upsert", lines,
                       content_type="application/x-ndjson")

    def search(self, space, words, top=5, where=None):
        self.prepare()
        query = {"inputs": {"text": words}, "top_k": top}
        if where:
            query["filter"] = where
        hits = self._call("POST", f"indexes/{self.index}/records/namespaces/{space}/search",
                          {"query": query})["result"]["hits"]
        return [{"id": h["_id"], "score": round(h["_score"], 4), **h["fields"]} for h in hits]

    def forget(self, space):
        """Empties a namespace. An empty one answers 404, which is the same outcome."""
        self.prepare()
        try:
            self._call("POST", f"indexes/{self.index}/vectors/delete", {"deleteAll": True, "namespace": space})
        except NotConnected:
            raise
        except GatewayError as error:
            if "404" not in str(error):
                raise


class HybridMemory(Memory):
    """The same calls. The stores' sentences are also kept in a document index, where one search ranks them
    by meaning (Pinecone embeds the text) and by their exact words (BM25), and fuses the two rankings.
    Without that index, or while it doesn't answer, the search by meaning in `Memory` does the work.
    `python3 -m gift_exit.fill` makes the index; nothing here does, as the connector can't delete one."""

    def __init__(self, gateway=None, index=config.PINECONE_INDEX, documents=config.PINECONE_DOCUMENTS):
        super().__init__(gateway, index)
        self.documents = documents

    def _docs(self, call, body):
        return self.gateway.call("pinecone", "POST", f"indexes/{self.documents}/namespaces/stores/documents/{call}",
                                 body, headers={"x-pinecone-api-version": "2026-10"})

    def on_file(self):
        """{store: number of sentences} in the document index, counted from the IDs it lists."""
        names, found, page = {rules.short(s): s for s in rules.STORES}, {}, {}
        while True:
            answer = self._docs("list", {"limit": 100, **page})
            for d in answer["documents"]:
                store = names.get(d["_id"].partition("-")[0])
                if store:
                    found[store] = found.get(store, 0) + 1
            token = (answer.get("pagination") or {}).get("next")
            if not token:
                return found
            page = {"pagination_token": token}

    def put(self, space, records):
        super().put(space, records)
        if space == "stores":
            try:
                self.put_documents(records)
            except GatewayError as error:
                if "answered 404" not in str(error):  # 404: there is no such index
                    raise

    def put_documents(self, records):
        rows = [{"_id": f"{rules.short(r['store'])}-{r['_id']}",
                 **{k: r[k] for k in ("sentence", "store", "topic", "url", "fetched", "sha256")}} for r in records]
        for start in range(0, len(rows), 90):  # 96 is the most a request may hold when the index embeds
            self._docs("upsert", {"documents": rows[start:start + 90]})

    def search(self, space, words, top=5, where=None):
        if space == "stores" and not where:
            try:
                hits = self._fused(words, top)
                if hits:
                    return hits
            except NotConnected:
                raise
            except (GatewayError, KeyError, TypeError, ValueError):
                pass
        return super().search(space, words, top, where)

    def _fused(self, words, top, filed=None):
        """A store named in the question limits the search to its sentences. Each hit says what was searched
        and, as its score, the closeness in meaning, which is the number the search by meaning gives too."""
        filed = self.on_file() if filed is None else filed
        named = rules.stores_in(words, filed)
        body = {"score_by": [{"type": "embed", "fields": ["sentence"], "query": words},
                             {"type": "text", "fields": ["sentence"], "query": words}],
                "fusion": {"type": "rrf", "window": 1000, "include_scores": True}, "top_k": top, "include_fields": ["*"]}
        if named:
            body["filter"] = {"store": {"$in": named}}
        among = {"sentences": sum(filed[s] for s in named or filed), "stores": len(named or filed)}
        hits = []
        for m in self._docs("search", body)["matches"] if filed else []:
            meaning = m["_clauses"][0]
            hits.append({**{k: v for k, v in m.items() if not k.startswith("_")}, "id": m["_id"],
                         "score": round(meaning["score"], 4) if meaning else 0.0, "among": among})
        return hits


def in_context(store, topic, sentence):
    """A store sentence as the older index embeds it and as the reranker reads it."""
    return f"{store} gift return. {rules.TOPICS[topic]}: {sentence}"


class DayCount:
    """How many questions the reranker has put in order today (UTC), in one small file."""

    def __init__(self, file, limit):
        self.file, self.limit = file, limit
        self.lock, self.running = threading.Lock(), 0

    def used(self):
        try:
            kept = json.loads(self.file.read_text())
        except (FileNotFoundError, ValueError):
            return 0
        return kept["used"] if kept["day"] == now().date().isoformat() else 0

    def start(self):
        """Whether one more may run. Those still running are counted too, so two can't both be the last."""
        with self.lock:
            if self.used() + self.running >= self.limit:
                return False
            self.running += 1
            return True

    def end(self, reranked):
        with self.lock:
            self.running -= 1
            if reranked:
                beside = self.file.with_suffix(".new")
                beside.write_text(json.dumps({"day": now().date().isoformat(), "used": self.used() + 1}))
                beside.replace(self.file)


class RerankedMemory(HybridMemory):
    """The search by meaning finds the twenty sentences nearest a question and a reranker Pinecone hosts puts them in
    order, in one request. When the reranker isn't used, the order is that of the search by meaning and the journal says why.
    With `count`, only the first questions of a day are reranked. The document index gives the numbers in the line."""

    RERANKER, NEAREST = "bge-reranker-v2-m3", 20
    # Pinecone's rate-limits page (docs.pinecone.io/reference/api/database-limits/rate-limits, read 2026-12-27):
    # 500 rerank requests a month for this model on the Starter plan. The page is public.
    A_DAY = 40

    def __init__(self, gateway=None, index=config.PINECONE_INDEX, documents=config.PINECONE_DOCUMENTS, count=None):
        super().__init__(gateway, index, documents)
        self.count = DayCount(count, self.A_DAY) if count else None

    def search(self, space, words, top=5, where=None):
        if space == "stores" and not where:
            try:
                hits = self._counted(words, top)
                if hits:
                    return hits
            except NotConnected:
                raise
            except (GatewayError, KeyError, TypeError, ValueError, OSError) as error:
                said = " ".join(str(error).replace(words, "(the question)").split())[:200]
                print(f"ask: reranker not used: {type(error).__name__}: {said}", file=sys.stderr, flush=True)
            named = rules.stores_in(words, rules.STORES)  # the count from the document index may be what failed
            if named:
                hits = Memory.search(self, space, words, top, {"store": {"$in": named}})
                if hits:
                    return hits
        return Memory.search(self, space, words, top, where)

    def _counted(self, words, top):
        if not self.count:
            return self._reranked(words, top)
        if not self.count.start():
            print(f"ask: reranker not used: daily limit of {self.A_DAY} reached", file=sys.stderr, flush=True)
            return []
        hits = []
        try:
            hits = self._reranked(words, top)
        finally:
            self.count.end(bool(hits))
        return hits

    def _reranked(self, words, top):
        self.prepare()
        found = self._call("POST", f"indexes/{self.index}/records/namespaces/stores/search", {
            "query": {"inputs": {"text": words}, "top_k": max(top, self.NEAREST)},
            "rerank": {"model": self.RERANKER, "top_n": top, "rank_fields": ["chunk_text"], "parameters": {"truncate": "END"}}})
        if not found["usage"].get("rerank_units"):
            raise ValueError("not reranked")
        hits = [{"id": h["_id"], "score": round(h["_score"], 4), **h["fields"]} for h in found["result"]["hits"]]
        try:
            filed = self.on_file()
        except (GatewayError, KeyError, TypeError, ValueError):
            filed = {}
        if filed:
            among = {"sentences": sum(filed.values()), "stores": len(filed), "reranked": True}
            hits = [{**h, "among": among} for h in hits]
        return hits


class MergedMemory(RerankedMemory):
    """What the agent uses. The search by meaning finds twenty sentences, the hybrid search in the document index twenty more,
    and the reranker puts them all in order. A store named in the question limits both searches to its sentences."""

    def _reranked(self, words, top):
        filed = self.on_file()
        named = rules.stores_in(words, filed)
        near = Memory.search(self, "stores", words, self.NEAREST, {"store": {"$in": named}} if named else None)
        candidates = {}
        for hit in near + self._fused(words, self.NEAREST, filed):
            candidates.setdefault((hit["store"], hit["sentence"]), hit)
        candidates = list(candidates.values())
        if not candidates:
            return []
        found = self.gateway.call("pinecone", "POST", "rerank", {
            "model": self.RERANKER, "query": words, "top_n": top, "rank_fields": ["chunk_text"], "parameters": {"truncate": "END"},
            "documents": [{"chunk_text": in_context(h["store"], h["topic"], h["sentence"])} for h in candidates]},
            headers={"x-pinecone-api-version": "2026-10"})
        hits = [{**candidates[r["index"]], "score": round(r["score"], 4)} for r in found["data"]]
        if filed:
            among = {"sentences": sum(filed[s] for s in named or filed), "stores": len(named or filed), "reranked": True, "hybrid": True}
            hits = [{**h, "among": among} for h in hits]
        return hits


def sentence_id(store, text):
    return hashlib.sha256(f"{store}\n{text}".encode()).hexdigest()[:32]


class Model:
    """One call: a task, the material and perhaps a picture in, one JSON object out. The gateway
    is asked for the whole answer at once, with no streaming."""

    ROUTES = ("gemini", "openrouter", "local")
    PICTURES = ("image/jpeg", "image/png", "image/webp", "image/heic", "image/heif")
    # `local` is a llama.cpp server on this Sprite's own processor, used when no connector for a model is granted. It answers
    # one call at a time, and other parts of the agent do the two tasks that aren't listed.
    LOCAL_TASKS = (tasks.READ_NOTE, tasks.READ_PHOTO, tasks.THANK)
    LOCAL_PICTURES = ("image/jpeg", "image/png")
    LOCAL_TIMEOUT = 90

    def __init__(self, gateway=None, name=None, limits=None, records=None, local=None):
        self.gateway = gateway or Gateway()
        self.name = config.MODEL_NAME if name is None else name
        self.limits, self.records = limits, records
        self.local = config.LOCAL if local is None else local
        self.lock = threading.RLock()  # reentrant: a request takes its turn first, and its calls take it again

    def route(self):
        granted = self.gateway.connections()
        return next((r for r in self.ROUTES if (self.local if r == "local" else r in granted)), None)

    def ready(self):
        return bool(self.route() and self.name)

    def takes(self, task, unasked=False):
        """Whether this task goes to the model. `unasked` is work no one pressed a button for: a draft for each gift
        would keep the model on this Sprite busy for minutes after a reset, so that one waits to be asked."""
        return self.ready() and (self.route() != "local" or (task in self.LOCAL_TASKS and not unasked))

    def on_sprite(self):
        return self.ready() and self.route() == "local"

    @contextmanager
    def turn(self):
        """The model on this Sprite answers one caller at a time. A second one is told so at once."""
        if not self.on_sprite():
            yield
            return
        if not self.lock.acquire(blocking=False):
            raise Busy
        try:
            yield
        finally:
            self.lock.release()

    def ask(self, task, material, picture=None, fresh=False):
        """`picture` is (media type, bytes). The same question asked again is answered from the
        ledger's file unless `fresh`, so putting the household back costs no new calls."""
        if not self.ready():
            raise NotConnected("No model connector is granted to this Sprite.")
        text = json.dumps(material, ensure_ascii=False)
        key = hashlib.sha256(b"\0".join([self.name.encode(), task.encode(), text.encode(), *(
            (picture[0].encode(), picture[1]) if picture else ())])).hexdigest()
        known = None if fresh or not self.records else self.records.one("select body from answers where key=?", key)
        if known:
            return json.loads(known["body"])
        try:
            with self.turn():
                if self.limits:
                    self.limits.take("model")
                found = self._ask(task, text, picture)
        except (KeyError, IndexError, TypeError, AttributeError, ValueError) as error:
            raise GatewayError(f"The model's answer could not be read: {type(error).__name__}") from None
        if self.records:
            with self.records.write() as db:
                db.execute("delete from answers where at < ?", (stamp(now() - dt.timedelta(days=2)),))
                db.execute("insert or replace into answers values(?,?,?)", (key, stamp(), json.dumps(found, ensure_ascii=False)))
        return found

    def _ask(self, task, text, picture):
        ask = {"gemini": self._gemini, "openrouter": self._openrouter, "local": self._local}[self.route()]
        return self._object(ask(task, text, picture))

    def _gemini(self, task, text, picture):
        parts = [{"text": text}]
        if picture:
            parts.insert(0, {"inlineData": {"mimeType": picture[0], "data": base64.b64encode(picture[1]).decode()}})
        answer = self.gateway.call("gemini", "POST", f"v1beta/models/{self.name}:generateContent", {
            "systemInstruction": {"parts": [{"text": task}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"responseMimeType": "application/json"}})
        if not answer.get("candidates"):
            why = (answer.get("promptFeedback") or {}).get("blockReason", "no reason given")
            raise GatewayError(f"The model gave no answer: {why}")
        first = answer["candidates"][0]
        if first.get("finishReason", "STOP") != "STOP":
            raise GatewayError(f"The model stopped before the end: {first['finishReason']}")
        return "".join(p.get("text", "") for p in first["content"]["parts"] if not p.get("thought"))

    def _chat(self, task, text, picture):
        said = text
        if picture:
            said = [{"type": "text", "text": text}, {"type": "image_url", "image_url": {
                "url": f"data:{picture[0]};base64,{base64.b64encode(picture[1]).decode()}"}}]
        return {"model": self.name, "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": task}, {"role": "user", "content": said}]}

    def _openrouter(self, task, text, picture):
        answer = self.gateway.call("openrouter", "POST", "api/v1/chat/completions", self._chat(task, text, picture))
        return answer["choices"][0]["message"]["content"]

    def _local(self, task, text, picture):
        name, shape = tasks.SHAPES[task]
        said = {tasks.READ_NOTE: tasks.READ_NOTE_LOCAL, tasks.READ_PHOTO: tasks.READ_PHOTO_LOCAL, tasks.THANK: tasks.THANK_LOCAL}.get(task, task)
        body = json.dumps({**self._chat(said, text, picture), "temperature": 0, "response_format": {
            "type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": shape}}}).encode()
        try:
            status, answer = http("POST", f"{self.local}/v1/chat/completions", body, {"Content-Type": "application/json"}, self.LOCAL_TIMEOUT)
        except GatewayError:
            raise GatewayError("The model on this Sprite did not answer.") from None
        if status >= 300:
            raise GatewayError(f"The model on this Sprite answered {status}: {answer[:300].decode(errors='replace')}")
        return json.loads(answer)["choices"][0]["message"]["content"]

    @staticmethod
    def _object(out):
        found = json.loads(re.sub(r"^```(?:json)?|```$", "", out.strip()))
        if not isinstance(found, dict):
            raise ValueError("not an object")
        return found


class Ears:
    """Deepgram, prerecorded speech to text."""

    def __init__(self, gateway=None):
        self.gateway = gateway or Gateway()

    def ready(self):
        return "deepgram" in self.gateway.connections()

    def hear(self, audio, content_type):
        answer = self.gateway.call("deepgram", "POST", "v1/listen?model=nova-3&smart_format=true", audio,
                                   content_type=content_type)
        return answer["results"]["channels"][0]["alternatives"][0]["transcript"].strip()


class DiskFiles:
    """Photos and paperwork on the Sprite's disk."""

    place = "disk"

    def __init__(self, folder="files"):
        self.folder = config.DATA / folder

    def put(self, name, body, content_type):
        self.folder.mkdir(parents=True, exist_ok=True)
        ref = uuid.uuid4().hex
        (self.folder / ref).write_bytes(body)
        return ref

    def get(self, ref):
        if not re.fullmatch(r"[0-9a-f]{32}", ref):
            raise ValueError("not a file reference")
        return (self.folder / ref).read_bytes()

    def drop(self, ref):
        (self.folder / ref).unlink(missing_ok=True)

    def clear(self):
        if self.folder.exists():
            for file in self.folder.iterdir():
                file.unlink()


class BoxFiles:
    """The same two calls against Box, whose connector can't delete."""

    place = "box"

    def __init__(self, gateway=None, folder_id="0"):
        self.gateway, self.folder_id = gateway or Gateway(), folder_id

    def put(self, name, body, content_type):
        edge = uuid.uuid4().hex
        safe = re.sub(r"[^\w. -]", "_", name)[:80] or "file"
        about = json.dumps({"name": f"{edge[:8]} {safe}", "parent": {"id": self.folder_id}})
        form = (f'--{edge}\r\nContent-Disposition: form-data; name="attributes"\r\n\r\n{about}\r\n'
                f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="{safe}"\r\n'
                f"Content-Type: {content_type}\r\n\r\n").encode() + body + f"\r\n--{edge}--\r\n".encode()
        answer = self.gateway.call("box", "POST", "upload/files/content", form,
                                   content_type=f"multipart/form-data; boundary={edge}")
        return answer["entries"][0]["id"]

    def get(self, ref):
        return self.gateway.call("box", "GET", f"2.0/files/{int(ref)}/content", raw=True)

    def clear(self):
        pass


def files_for(gateway):
    return BoxFiles(gateway) if "box" in gateway.connections() else DiskFiles()
