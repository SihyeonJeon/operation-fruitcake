"""The Sprites gateway. Keys stay on its side; this side knows a provider and a connection ID."""
import json
import sys
import threading
import time
import urllib.error
import urllib.request

from . import config


# In the 502 the gateway gave to the first call after a sleep, three times out of three on 2026-12-27.
UNRESOLVED = b"could not resolve the upstream target"


class GatewayError(Exception):
    pass


class NotConnected(GatewayError):
    pass


class Busy(GatewayError):
    """The model on this Sprite has another caller's question. The message is written for the owner."""

    TEXT = "The model is reading something else. Try again in a minute."

    def __init__(self):
        super().__init__(self.TEXT)


def http(method, url, body=None, headers=None, timeout=125):
    request = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise GatewayError(f"The gateway could not be reached: {error}") from None


class Gateway:
    # A question sent beside the warm-up got the 502 above after about 15 s, two times out of two on 2026-12-27.
    # With this wait, on the same day: two questions sent as the first request answered in about 5 s without a 502. One
    # sent at the same moment as "/" waited 1.5 s after the warm-up and still got the 502, and the second try answered.
    SETTLED, LONGEST, STEP = 1.5, 10.0, 0.05

    def __init__(self, send=http):
        self.send = send
        self.found, self.found_at = {}, 0
        self.warm_up = None  # the last warm-up: (its thread, when it started)

    def warming(self, thread):
        """Called just before `thread` starts, so that no call made beside it can miss it."""
        self.warm_up = thread, time.monotonic()

    def settle(self, provider, method, path):
        """Waits until the warm-up has finished and `SETTLED` seconds have passed since it started, for `LONGEST` seconds
        at most. The warm-up's own call doesn't wait."""
        began = at = time.monotonic()
        while at - began < self.LONGEST and self.warm_up:
            thread, started = self.warm_up
            if thread is threading.current_thread():
                return
            left = began + self.LONGEST - at
            if not thread.is_alive():
                left = min(left, started + self.SETTLED - at)
            if left <= 0:
                break
            time.sleep(min(self.STEP, left))
            at = time.monotonic()
        if at > began:
            print(f"gateway: {provider} {method} {path.partition('?')[0]} waited {at - began:.1f} s for the warm-up",
                  file=sys.stderr, flush=True)

    def connections(self):
        """{provider: connection ID}, as granted to this Sprite right now. A new connector is
        picked up within a minute, with nothing to configure here."""
        if time.monotonic() - self.found_at > 60 or not self.found_at:
            try:
                status, body = self.send("GET", f"{config.GATEWAY}/list", timeout=10)
                listed = json.loads(body).get("connections", []) if status == 200 else []
            except (GatewayError, ValueError):
                listed = []
            self.found = {c["provider"]: c["id"] for c in listed}
            self.found_at = time.monotonic()
        return self.found

    def call(self, provider, method, path, body=None, content_type="application/json", headers=None, raw=False):
        self.settle(provider, method, path)
        connection = self.connections().get(provider)
        if not connection:
            raise NotConnected(f"The {provider} connector is not granted to this Sprite.")
        if body is not None and not isinstance(body, bytes):
            body = json.dumps(body).encode()
        request = (method, f"{config.GATEWAY}/{provider}/{connection}/{path}", body, {"Content-Type": content_type, **(headers or {})})
        status, answer = self.send(*request)
        if status == 502 and UNRESOLVED in answer:
            print(f"gateway: {provider} {method} {path.partition('?')[0]} answered 502 (upstream not resolved), sent again",
                  file=sys.stderr, flush=True)
            time.sleep(1.0)
            status, answer = self.send(*request)
        if status >= 300:
            raise GatewayError(f"{provider} answered {status}: {answer[:300].decode(errors='replace')}")
        if raw:
            return answer
        return json.loads(answer) if answer else {}
