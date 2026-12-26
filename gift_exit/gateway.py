"""The Sprites gateway. Keys stay on its side; this side knows a provider and a connection ID."""
import json
import time
import urllib.error
import urllib.request

from . import config


class GatewayError(Exception):
    pass


class NotConnected(GatewayError):
    pass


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
    def __init__(self, send=http):
        self.send = send
        self.found, self.found_at = {}, 0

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
        connection = self.connections().get(provider)
        if not connection:
            raise NotConnected(f"The {provider} connector is not granted to this Sprite.")
        if body is not None and not isinstance(body, bytes):
            body = json.dumps(body).encode()
        status, answer = self.send(method, f"{config.GATEWAY}/{provider}/{connection}/{path}", body,
                                   {"Content-Type": content_type, **(headers or {})})
        if status >= 300:
            raise GatewayError(f"{provider} answered {status}: {answer[:300].decode(errors='replace')}")
        if raw:
            return answer
        return json.loads(answer) if answer else {}
