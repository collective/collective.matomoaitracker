from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from shipper.matomo_ai_shipper import LogReader
from shipper.matomo_ai_shipper import main
from shipper.matomo_ai_shipper import parse_networks
from shipper.matomo_ai_shipper import PloneClient
from shipper.matomo_ai_shipper import Shipper
from shipper.matomo_ai_shipper import State
from shipper.matomo_ai_shipper import to_event
from threading import Thread

import json
import os
import pytest
import time


def log_line(url="/page", **overrides):
    """A line as varnishncsa writes it with varnishncsa/ai-bots.format."""
    values = {
        "time": "1791100000",
        "client_ip": "10.0.0.2",
        "forwarded_for": "192.0.2.10, 10.0.0.1",
        "host": "www.example.org",
        "url": url,
        "status": "200",
        "bytes": "1234",
        "content_type": "application/pdf",
        "duration_us": "12345",
        "handling": "hit",
        "category": "user",
        "user_agent": "Claude-User/1.0",
        "referrer": "",
    }
    values.update(overrides)
    return json.dumps(values) + "\n"


class TestToEvent:
    def test_full_line(self):
        assert to_event(log_line("/page?q=1")) == {
            "time": 1791100000,
            "url": "https://www.example.org/page?q=1",
            "user_agent": "Claude-User/1.0",
            "ip": "192.0.2.10",
            "status": 200,
            "bytes": 1234,
            "duration_ms": 12,
            "cache": "hit",
            "content_type": "application/pdf",
        }

    @pytest.mark.parametrize(
        "forwarded_for, client_ip, trusted, expected",
        [
            # What the client sent itself is on the left.
            ("6.6.6.6, 203.0.113.7", "10.0.0.2", "", "203.0.113.7"),
            ("6.6.6.6, 203.0.113.7, 10.0.0.1", "10.0.0.2", "", "203.0.113.7"),
            ("6.6.6.6", "203.0.113.7", "", "203.0.113.7"),
            ("6.6.6.6, 2001:db8::7", "fd00::2", "", "2001:db8::7"),
            ("6.6.6.6, 203.0.113.7", "::ffff:10.0.0.2", "", "203.0.113.7"),
            # A proxy with a public address.
            ("203.0.113.7, 198.51.100.1", "10.0.0.2", "", "198.51.100.1"),
            (
                "6.6.6.6, 203.0.113.7, 198.51.100.1",
                "10.0.0.2",
                "198.51.100.0/24",
                "203.0.113.7",
            ),
            # A client in the private network.
            ("10.0.0.9, 10.0.0.1", "10.0.0.2", "", "10.0.0.9"),
            # Not an address: only a client sends that.
            ("6.6.6.6, unknown, 10.0.0.1", "10.0.0.2", "", "10.0.0.1"),
            ("", "", "", None),
        ],
    )
    def test_client_ip(self, forwarded_for, client_ip, trusted, expected):
        event = to_event(
            log_line(forwarded_for=forwarded_for, client_ip=client_ip),
            trusted_proxies=parse_networks(trusted),
        )

        assert event is not None
        assert event.get("ip") == expected

    def test_missing_headers(self):
        event = to_event(
            log_line(
                forwarded_for="",
                bytes="-",
                content_type="",
                referrer="https://a.b/",
            )
        )

        assert event is not None
        assert event["url"] == "https://www.example.org/page"
        assert event["ip"] == "10.0.0.2"
        assert event["referrer"] == "https://a.b/"
        assert "bytes" not in event
        assert "content_type" not in event

    def test_web_bot_auth_headers(self):
        event = to_event(
            log_line(
                user_agent="Mozilla/5.0 Chrome/140.0",
                category="agent",
                signature="sig1=:abc=:",
                signature_input='sig1=("@authority");tag="web-bot-auth"',
                signature_agent='"https://chatgpt.com"',
            )
        )

        assert event is not None
        assert event["signature"] == "sig1=:abc=:"
        assert event["signature_input"] == 'sig1=("@authority");tag="web-bot-auth"'
        assert event["signature_agent"] == '"https://chatgpt.com"'

    def test_no_web_bot_auth_headers(self):
        event = to_event(log_line(signature="", signature_input="", signature_agent=""))

        assert event is not None
        assert "signature" not in event
        assert "signature_input" not in event
        assert "signature_agent" not in event

    def test_scheme(self):
        event = to_event(log_line(), scheme="http")

        assert event is not None
        assert event["url"] == "http://www.example.org/page"

    def test_proto_of_1_0_0a1_is_ignored(self):
        event = to_event(log_line(proto="http"))

        assert event is not None
        assert event["url"] == "https://www.example.org/page"

    @pytest.mark.parametrize(
        "line",
        [
            "not json",
            "[]",
            log_line(host=""),
            log_line(url="http://other.example/"),
            log_line(time="yesterday"),
        ],
    )
    def test_unusable_lines(self, line):
        assert to_event(line) is None


class TestLogReader:
    def test_reads_complete_lines_only(self, tmp_path):
        log = tmp_path / "ai-bots.log"
        log.write_text("one\ntwo\nthr")
        reader = LogReader(log)

        assert reader.read_lines(10) == [b"one\n", b"two\n"]
        assert reader.offset == 8

        with log.open("a") as f:
            f.write("ee\n")
        assert reader.read_lines(10) == [b"three\n"]

    def test_limit(self, tmp_path):
        log = tmp_path / "ai-bots.log"
        log.write_text("one\ntwo\nthree\n")
        reader = LogReader(log)

        assert reader.read_lines(2) == [b"one\n", b"two\n"]
        assert reader.read_lines(2) == [b"three\n"]

    def test_continues_at_saved_position(self, tmp_path):
        log = tmp_path / "ai-bots.log"
        log.write_text("one\ntwo\n")
        reader = LogReader(log, log.stat().st_ino, 4)

        assert reader.read_lines(10) == [b"two\n"]

    def test_waits_for_the_file(self, tmp_path):
        log = tmp_path / "ai-bots.log"
        reader = LogReader(log)

        assert reader.read_lines(10) == []
        log.write_text("one\n")
        assert reader.read_lines(10) == [b"one\n"]

    def test_follows_rotation(self, tmp_path):
        log = tmp_path / "ai-bots.log"
        log.write_text("one\n")
        reader = LogReader(log)
        assert reader.read_lines(10) == [b"one\n"]

        # Written after reading, before varnishncsa reopens its file.
        with log.open("a") as f:
            f.write("two\n")
        log.rename(tmp_path / "ai-bots.log.1")
        log.write_text("three\n")

        assert reader.read_lines(10) == [b"two\n"]
        assert reader.read_lines(10) == []
        assert reader.read_lines(10) == [b"three\n"]
        assert reader.inode == log.stat().st_ino

    def test_saved_position_in_rotated_file(self, tmp_path):
        log = tmp_path / "ai-bots.log"
        log.write_text("one\ntwo\n")
        inode = log.stat().st_ino
        log.rename(tmp_path / "ai-bots.log.1")
        log.write_text("three\n")

        reader = LogReader(log, inode, 4)

        assert reader.read_lines(10) == [b"two\n"]
        assert reader.read_lines(10) == []
        assert reader.read_lines(10) == [b"three\n"]

    def test_follows_copytruncate(self, tmp_path):
        log = tmp_path / "ai-bots.log"
        log.write_text("one\ntwo\n")
        reader = LogReader(log)
        assert len(reader.read_lines(10)) == 2

        log.write_text("x\n")

        assert reader.read_lines(10) == [b"x\n"]


class TestState:
    def test_save_and_load(self, tmp_path):
        state = State(tmp_path / "state.json")

        assert state.load() == (None, 0)
        state.save(12, 34)
        assert state.load() == (12, 34)
        assert os.listdir(tmp_path) == ["state.json"]


class FakePlone:
    """The @@matomoaitracker view on a random local port."""

    def __init__(self):
        self.received = []
        self.statuses = []
        self.headers = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                fake.headers.append(dict(self.headers))
                status = fake.statuses.pop(0) if fake.statuses else 200
                if status == 200:
                    events = json.loads(body)["events"]
                    fake.received.append(events)
                    payload = {"tracked": len(events), "rejected": 0, "skipped": 0}
                elif status == 302:
                    payload = {}
                else:
                    payload = {"error": "test"}
                data = json.dumps(payload).encode()
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", "/require_login")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format, *args):  # noqa: A002 - as in the base class
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/Plone"
        Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def plone():
    fake = FakePlone()
    yield fake
    fake.stop()


class TestPloneClient:
    def test_sends_events_with_basic_auth(self, plone):
        client = PloneClient(plone.url, "shipper", "secret")

        assert client.send([{"time": 1}]) is True
        assert plone.received == [[{"time": 1}]]
        assert plone.headers[0]["Authorization"] == "Basic c2hpcHBlcjpzZWNyZXQ="

    @pytest.mark.parametrize("status", [302, 401, 403, 500, 502, 503])
    def test_retries(self, plone, status):
        plone.statuses = [status]

        assert PloneClient(plone.url, "shipper", "secret").send([{}]) is False
        assert plone.received == []

    @pytest.mark.parametrize("status", [400, 413])
    def test_drops_batches_that_can_never_succeed(self, plone, status):
        plone.statuses = [status]

        assert PloneClient(plone.url, "shipper", "secret").send([{}]) is True

    def test_unreachable(self, plone):
        plone.stop()

        assert PloneClient(plone.url, "shipper", "secret").send([{}]) is False


class TestShipper:
    def make_shipper(self, tmp_path, plone, batch_size=2):
        log = tmp_path / "ai-bots.log"
        state = State(tmp_path / "state.json")
        shipper = Shipper(
            LogReader(log, *state.load()),
            state,
            PloneClient(plone.url, "shipper", "secret"),
            batch_size=batch_size,
            flush_interval=0,
            max_backoff=0.01,
        )
        return log, state, shipper

    def test_ships_batches_and_saves_the_position(self, tmp_path, plone):
        log, state, shipper = self.make_shipper(tmp_path, plone)
        log.write_text(log_line("/1") + log_line("/2") + "garbage\n" + log_line("/3"))

        assert shipper.run_once() is True
        assert shipper.run_once() is True

        urls = [event["url"] for batch in plone.received for event in batch]
        assert urls == [
            "https://www.example.org/1",
            "https://www.example.org/2",
            "https://www.example.org/3",
        ]
        assert state.load() == (log.stat().st_ino, log.stat().st_size)

    def test_retries_until_plone_accepts(self, tmp_path, plone):
        log, state, shipper = self.make_shipper(tmp_path, plone)
        log.write_text(log_line("/1"))
        plone.statuses = [503, 502, 401]

        assert shipper.run_once() is True

        assert len(plone.headers) == 4
        assert len(plone.received) == 1
        assert state.load()[1] == log.stat().st_size

    def test_continues_after_restart(self, tmp_path, plone):
        log, _state, shipper = self.make_shipper(tmp_path, plone)
        log.write_text(log_line("/1"))
        shipper.run_once()

        with log.open("a") as f:
            f.write(log_line("/2"))
        _log, _state, restarted = self.make_shipper(tmp_path, plone)
        restarted.run_once()

        assert [batch[0]["url"] for batch in plone.received] == [
            "https://www.example.org/1",
            "https://www.example.org/2",
        ]

    def test_position_is_kept_when_stopped_during_an_outage(self, tmp_path, plone):
        log, state, shipper = self.make_shipper(tmp_path, plone)
        log.write_text(log_line("/1"))
        plone.stop()
        running = Thread(target=shipper.run_once)
        running.start()

        time.sleep(0.5)
        assert running.is_alive(), "the shipper should keep retrying"
        shipper.stop()
        running.join(5)

        assert not running.is_alive()
        assert state.load() == (None, 0)


class TestMain:
    @pytest.fixture
    def started(self, monkeypatch, tmp_path):
        """The shipper main() would run, without running it."""
        shippers = []
        monkeypatch.setattr(Shipper, "run", lambda self: shippers.append(self))
        monkeypatch.setenv("MATOMO_AI_PLONE_URL", "http://plone:8080/Plone")
        monkeypatch.setenv("MATOMO_AI_USERNAME", "shipper")
        monkeypatch.setenv("MATOMO_AI_PASSWORD", "secret")
        monkeypatch.setenv("MATOMO_AI_LOG_FILE", str(tmp_path / "ai-bots.log"))
        monkeypatch.setenv("MATOMO_AI_STATE_FILE", str(tmp_path / "state.json"))
        return shippers

    def test_options_from_the_environment(self, started, monkeypatch):
        monkeypatch.setenv("MATOMO_AI_BATCH_SIZE", "10")
        monkeypatch.setenv("MATOMO_AI_FLUSH_INTERVAL", "1")
        monkeypatch.setenv("MATOMO_AI_MAX_BACKOFF", "60")
        monkeypatch.setenv("MATOMO_AI_SCHEME", "https")

        assert main([]) == 0

        shipper = started[0]
        assert shipper.batch_size == 10
        assert shipper.flush_interval == 1.0
        assert shipper.max_backoff == 60.0
        assert shipper.scheme == "https"

    def test_defaults(self, started):
        assert main([]) == 0

        shipper = started[0]
        assert shipper.batch_size == 100
        assert shipper.scheme == "https"
        assert shipper.trusted_proxies == ()

    def test_trusted_proxies(self, started, monkeypatch):
        monkeypatch.setenv("MATOMO_AI_TRUSTED_PROXIES", "198.51.100.1, 2001:db8::/32")

        assert main([]) == 0

        assert started[0].trusted_proxies == parse_networks(
            "198.51.100.1,2001:db8::/32"
        )

    def test_invalid_trusted_proxies(self, started, monkeypatch):
        monkeypatch.setenv("MATOMO_AI_TRUSTED_PROXIES", "proxy.example.org")

        with pytest.raises(SystemExit):
            main([])

    def test_options_override_the_environment(self, started, monkeypatch):
        monkeypatch.setenv("MATOMO_AI_SCHEME", "http")

        assert main(["--scheme", "https", "--flush-interval", "2"]) == 0

        assert started[0].scheme == "https"
        assert started[0].flush_interval == 2.0

    def test_default_scheme_option_of_1_0_0a1(self, started):
        assert main(["--default-scheme", "https"]) == 0

        assert started[0].scheme == "https"

    def test_wrong_scheme_in_the_environment(self, started, monkeypatch):
        monkeypatch.setenv("MATOMO_AI_SCHEME", "ftp")

        with pytest.raises(SystemExit):
            main([])
        assert started == []
