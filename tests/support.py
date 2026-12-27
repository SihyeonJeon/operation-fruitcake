import json
import os
import tempfile
from pathlib import Path

os.environ.setdefault("GIFT_EXIT_DATA", tempfile.mkdtemp(prefix="gift-exit-test-"))
os.environ["GIFT_EXIT_MODEL"] = "fixture-model"
os.environ["GIFT_EXIT_LOOK"] = "plain"  # most tests read the unstyled pages; test_frame_a turns the other look on

from gift_exit.agent import Agent  # noqa: E402
from gift_exit.gateway import Gateway  # noqa: E402
from gift_exit.pages import Library, Page  # noqa: E402
from gift_exit.records import Records  # noqa: E402
from gift_exit.wake import Automations, Waker  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"

STORE_PAGE = b"""<html><head><title>Returns</title></head><body><nav>""" + b"<p>Menu item here</p>" * 1 + b"""</nav>
<h2>Gifts</h2><p>With a gift receipt, we refund the <b>recipient</b> on a Sample Store gift card.</p>
<p>For gifts returned by mail, we will credit the gift purchaser and notify them via email.</p>
<p>Gifts bought in December can be returned within 30 days of purchase. Please bring your gift receipt to any store.</p>
<p>We will not refund the giver&rsquo;s card for a gift returned in store.</p>""" + b"".join(
    b"<p>Filler line number %d about other things.</p>" % i for i in range(25)) + b"</body></html>"


def page(body=STORE_PAGE, store="Target"):
    return Page(store, "https://store.example/returns", "2026-12-26T00:00:00Z", body)


class FixtureGateway:
    """Stands where HTTP does. `answers` maps a piece of the URL to a fixture name."""

    def __init__(self, granted=(), answers=None):
        self.granted, self.answers, self.calls = granted, answers or {}, []

    def __call__(self, method, url, body=None, headers=None, timeout=0):
        self.calls.append((method, url, body))
        if url.endswith("/gateway/list"):
            return 200, json.dumps({"connections": [{"provider": p, "id": "fixture-id"} for p in self.granted]}).encode()
        for piece, name in self.answers.items():
            if piece in url:
                return 200, (FIXTURES / f"{name}.json").read_bytes()
        return 500, b"no fixture for this call"


class FakeSchedule(Automations):
    def __init__(self):
        self.held = {}

    def names(self):
        return set(self.held)

    def create(self, name, at):
        assert len(self.held) < 10, "a Sprite holds ten automations"
        self.held[name] = at

    def delete(self, name):
        del self.held[name]


def agent(granted=(), answers=None, body=STORE_PAGE, status=200):
    records = Records(":memory:")
    sent = FixtureGateway(granted, answers)
    made = Agent(records, Gateway(sent), Library(records, lambda url: (status, body, "")),
                 waker=Waker(records, FakeSchedule()))
    made.sent = sent
    made.gateway.SETTLED = 0  # a call beside a warm-up waits for its end only, so no test sleeps for a second and a half
    return made
