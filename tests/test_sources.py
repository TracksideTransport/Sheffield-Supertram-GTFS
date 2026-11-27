import json
from pathlib import Path

import pytest

from supertram_gtfs.sources import (
    HttpFetch,
    LiveSource,
    ReplaySource,
    SourceBlocked,
    SourceError,
)

SRC = Path(__file__).parent / "fixtures/boards/9400ZZSYCAT2_2026-11-27T155453Z.json"
PAGE_OK = b'<html><input type="hidden" id="cryptoToken" value="TOKEN123" /></html>'


def payload(request_time="2026-11-27T15:54:53+00:00"):
    p = json.loads(SRC.read_text())
    p["request_time"] = request_time
    return p


def write_fixtures(tmp_path, times):
    for i, t in enumerate(times):
        (tmp_path / f"9400ZZSYCAT2_{i}.json").write_text(json.dumps(payload(t)))


def test_replay_yields_boards_in_order(tmp_path):
    write_fixtures(tmp_path, ["2026-11-27T16:00:00+00:00", "2026-11-27T15:00:00+00:00"])
    boards = list(ReplaySource(tmp_path, speed=0).boards())
    assert [b.fetched_at.hour for b in boards] == [15, 16]


def test_replay_sleeps_scaled_gaps(tmp_path):
    write_fixtures(tmp_path, ["2026-11-27T15:00:00+00:00", "2026-11-27T15:01:00+00:00"])
    slept = []
    list(ReplaySource(tmp_path, speed=2.0, sleep=slept.append).boards())
    assert slept == [30.0]


def test_replay_speed_zero_never_sleeps(tmp_path):
    write_fixtures(tmp_path, ["2026-11-27T15:00:00+00:00", "2026-11-27T15:01:00+00:00"])
    slept = []
    list(ReplaySource(tmp_path, speed=0, sleep=slept.append).boards())
    assert slept == []


def test_live_rejects_interval_under_60():
    with pytest.raises(ValueError):
        LiveSource(["9400ZZSYCAT2"], fetch=lambda a: {}, min_interval_s=59)


def test_live_yields_one_board_per_stop_per_cycle_and_waits_out_the_interval():
    slept = []
    clock = iter([0.0, 3.0])
    src = LiveSource(
        ["9400ZZSYCAT2"], fetch=lambda a: payload(), sleep=slept.append,
        now=lambda: next(clock), request_gap_s=0, max_cycles=1,
    )
    boards = list(src.boards())
    assert len(boards) == 1 and boards[0].stop_id == "9400ZZSYCAT2"
    assert slept == [57.0]


def test_live_backs_off_on_source_error_then_succeeds():
    calls, slept = [], []

    def fetch(atco):
        calls.append(atco)
        if len(calls) < 3:
            raise SourceError("503")
        return payload()

    src = LiveSource(["9400ZZSYCAT2"], fetch=fetch, sleep=slept.append, now=lambda: 0.0,
                     request_gap_s=0, max_cycles=1)
    assert len(list(src.boards())) == 1
    assert slept[:2] == [5, 10]


def test_live_source_blocked_propagates_and_stops():
    def fetch(atco):
        raise SourceBlocked("bot check")

    src = LiveSource(["9400ZZSYCAT2"], fetch=fetch, sleep=lambda s: None, now=lambda: 0.0,
                     request_gap_s=0, max_cycles=3)
    with pytest.raises(SourceBlocked):
        list(src.boards())


def test_live_does_not_write_credentials_from_ids():
    p = payload()
    p["id"] = "https://example.test/x?app_id=A&app_key=SECRET"
    p["departures"]["all"][0]["id"] = "https://t?app_key=SECRET"
    src = LiveSource(["9400ZZSYCAT2"], fetch=lambda a: p, sleep=lambda s: None,
                     now=lambda: 0.0, request_gap_s=0, max_cycles=1)
    (board,) = src.boards()
    assert "SECRET" not in repr(board) and "app_key" not in repr(board)


def fake_transport(responses):
    seen = []

    def transport(url, headers, timeout):
        seen.append((url, headers))
        return responses[len(seen) - 1]

    transport.seen = seen
    return transport


def test_http_fetch_raises_source_blocked_on_403():
    t = fake_transport([(403, b"blocked", "text/html")])
    with pytest.raises(SourceBlocked):
        HttpFetch("supertram-gtfs-poc/0.1", transport=t)("9400ZZSYCAT2")


def test_http_fetch_raises_source_blocked_on_html_body():
    t = fake_transport([(200, PAGE_OK, "text/html"), (200, b"<html>captcha</html>", "text/html")])
    with pytest.raises(SourceBlocked):
        HttpFetch("supertram-gtfs-poc/0.1", transport=t)("9400ZZSYCAT2")


def test_http_fetch_raises_source_blocked_when_page_is_a_bot_check():
    t = fake_transport([(200, b"<html>Radware Captcha perfdrive</html>", "text/html")])
    with pytest.raises(SourceBlocked):
        HttpFetch("supertram-gtfs-poc/0.1", transport=t)("9400ZZSYCAT2")


def test_http_fetch_raises_source_error_on_5xx():
    t = fake_transport([(200, PAGE_OK, "text/html"), (503, b"", "text/plain")])
    with pytest.raises(SourceError):
        HttpFetch("supertram-gtfs-poc/0.1", transport=t)("9400ZZSYCAT2")


def test_http_fetch_returns_json_and_sends_descriptive_user_agent():
    t = fake_transport([(200, PAGE_OK, "text/html"),
                        (200, json.dumps(payload()).encode(), "application/json")])
    result = HttpFetch("supertram-gtfs-poc/0.1", transport=t)("9400ZZSYCAT2")
    assert result["departures"]["all"]
    assert t.seen[1][0].endswith("/departures/bus/TOKEN123/9400ZZSYCAT2")
    assert all(h.get("User-Agent") == "supertram-gtfs-poc/0.1" for _, h in t.seen)


def test_live_circuit_breaker_after_five_consecutive_failures():
    def fetch(atco):
        raise SourceError("503")

    src = LiveSource(["9400ZZSYCAT1", "9400ZZSYCAT2"], fetch=fetch, sleep=lambda s: None,
                     now=lambda: 0.0, request_gap_s=0, max_cycles=10)
    with pytest.raises(SourceBlocked):
        list(src.boards())


def test_http_fetch_5xx_with_bot_marker_is_blocked():
    t = fake_transport([(200, PAGE_OK, "text/html"), (503, b"<html>Captcha challenge</html>", "text/html")])
    with pytest.raises(SourceBlocked):
        HttpFetch("supertram-gtfs-poc/0.1", transport=t)("9400ZZSYCAT2")


def test_http_fetch_missing_token_is_blocked():
    t = fake_transport([(200, b"<html>no token here</html>", "text/html")])
    with pytest.raises(SourceBlocked):
        HttpFetch("supertram-gtfs-poc/0.1", transport=t)("9400ZZSYCAT2")


def test_default_transport_wraps_network_errors(monkeypatch):
    import urllib.error
    import urllib.request

    from supertram_gtfs import sources

    class Boom:
        def open(self, *a, **k):
            raise urllib.error.URLError("connection reset TOKEN123")

    monkeypatch.setattr(urllib.request, "build_opener", lambda *a: Boom())
    with pytest.raises(SourceError) as err:
        sources.default_transport("https://example.invalid/TOKEN123/x", {}, 1)
    assert "TOKEN123" not in str(err.value)
