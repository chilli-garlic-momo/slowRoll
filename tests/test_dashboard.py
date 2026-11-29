from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

from slowroll.dashboard import Cache, make_server, snapshot
from slowroll.flagsmith import SlowrollError
from slowroll.health import Health
from slowroll.state import State
from slowroll.tick import apply, save
from test_tick import CFG, NOW, FakeFs, FakeGh


class RichGh(FakeGh):
    """FakeGh stores comments in a dict called `comments`; the real client has a method of that name."""

    repo = "o/r"
    approved_value = False

    def __init__(self):
        super().__init__()
        self.store = self.__dict__.pop("comments")

    def create_issue(self, title, body):
        issue = {"number": len(self.issues) + 1, "title": title}
        self.issues.append(issue)
        self.store[issue["number"]] = []
        self.writes.append("issue")
        return issue

    def first_comment(self, number):
        return self.store[number][0] if self.store[number] else None

    def add_comment(self, number, body):
        self.writes.append("comment")
        c = {"id": sum(len(v) for v in self.store.values()) + 1, "body": body}
        self.store[number].append(c)
        return c

    def update_comment(self, comment_id, body):
        self.writes.append("update")
        for cs in self.store.values():
            for c in cs:
                if c["id"] == comment_id:
                    c["body"] = body

    def comments(self, number):
        return [dict(c, created_at="2026-11-29T00:00:00Z") for c in self.store[number]]

    def approved(self, number):
        return self.approved_value


def rich():
    fs, gh = FakeFs(), RichGh()
    apply(CFG, fs, gh, NOW, out=lambda _: None)
    return fs, gh


def test_snapshot_idle_after_apply():
    fs, gh = rich()
    snap = snapshot(CFG, fs, gh, lambda url: Health(True), NOW)
    assert snap["status"] == "idle" and snap["percent"] == 5 and snap["override"] == "off"
    assert snap["health"] == {"healthy": True, "detail": None}
    assert snap["errors"] == [] and snap["issue_url"] == "https://github.com/o/r/issues/1"


def test_snapshot_events_exclude_status_comment_and_are_newest_first():
    fs, gh = rich()
    issue = gh.find_issue("Slowroll: f")
    gh.add_comment(issue["number"], "first event")
    gh.add_comment(issue["number"], "second event")
    snap = snapshot(CFG, fs, gh, lambda url: Health(None, "x"), NOW)
    assert [e["text"] for e in snap["events"]] == ["second event", "first event"]


def test_snapshot_waiting_reports_approval():
    fs, gh = rich()
    from slowroll.tick import load
    issue = load(CFG, gh)
    save(CFG, gh, issue, State(status="waiting", index=1), None, NOW)
    gh.approved_value = True
    assert snapshot(CFG, fs, gh, lambda u: Health(True), NOW)["approved"] is True


def test_snapshot_survives_flagsmith_error():
    fs, gh = rich()

    def boom(*a):
        raise SlowrollError("down")

    fs.find_segment = boom
    snap = snapshot(CFG, fs, gh, lambda u: Health(True), NOW)
    assert snap["status"] == "idle"
    assert any(e.startswith("flagsmith:") for e in snap["errors"])


def test_snapshot_github_error_reported():
    fs, gh = rich()
    gh.find_issue = lambda *a, **k: (_ for _ in ()).throw(SlowrollError("rate limited"))
    snap = snapshot(CFG, fs, gh, lambda u: Health(True), NOW)
    assert "github: rate limited" in snap["errors"] and "status" not in snap


def test_snapshot_no_issue():
    snap = snapshot(CFG, FakeFs(), FakeGh(), lambda u: Health(True), NOW)
    assert snap["status"] == "no-issue"


def test_snapshot_does_not_write():
    fs, gh = rich()
    fs.writes.clear()
    gh.writes.clear()
    snapshot(CFG, fs, gh, lambda u: Health(False, "bad"), NOW)
    assert fs.writes == [] and gh.writes == []


def test_cache_limits_upstream_calls_and_survives_errors():
    t = [0.0]
    calls = []

    def build():
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("x")
        return {"n": len(calls), "errors": []}

    c = Cache(build, 10, clock=lambda: t[0])
    assert c.get()["n"] == 1 and c.get()["n"] == 1 and len(calls) == 1
    t[0] = 11
    out = c.get()
    assert out["n"] == 1 and out["errors"] == ["refresh failed: RuntimeError: x"]


def serve_once(cache):
    server = make_server(cache, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def test_http_routes_and_read_only():
    server, base = serve_once(Cache(lambda: {"flag": "f", "errors": []}, 5))
    try:
        assert b"Slowroll" in urllib.request.urlopen(base + "/").read()
        assert json.load(urllib.request.urlopen(base + "/api/status"))["flag"] == "f"
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            req = urllib.request.Request(base + "/api/status", data=b"{}", method=method)
            try:
                urllib.request.urlopen(req)
                raise AssertionError("expected 405")
            except urllib.error.HTTPError as e:
                assert e.code == 405
        try:
            urllib.request.urlopen(base + "/nope")
            raise AssertionError("expected 404")
        except urllib.error.HTTPError as e:
            assert e.code == 404
    finally:
        server.shutdown()
        server.server_close()


def test_snapshot_reports_network_errors_without_crashing():
    import requests

    fs, gh = rich()

    def down(*a, **k):
        raise requests.ConnectionError("boom")

    gh.find_issue = down
    snap = snapshot(CFG, fs, gh, lambda u: Health(True), NOW)
    assert any("ConnectionError: boom" in e for e in snap["errors"])
