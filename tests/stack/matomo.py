"""What Matomo tracked, from the fake Matomo or from a real one.

Both return the tracked requests for a marker as records, dicts with:

- ``idsite``: the Matomo site
- ``mode``: ``chatbot`` for Matomo's AI Chatbots report (recMode=1), ``visit``
  for a visit in the AI bots site (bots=1)
- ``url``: the tracked URL, ``download``: whether it was tracked as a download
- ``time``: Unix time of the request
- ``category``, ``cache``, ``bot``: the custom dimensions of a visit; for a
  chatbot request of a real Matomo, ``bot`` is the AI chatbot Matomo detected
- ``source``, ``http_status``, ``bytes``, ``duration``: of a chatbot request

The fake Matomo records what Plone sent.  A real Matomo is asked what it
stored: the visits through its Live API, the chatbot requests from its
database, as no API returns them one by one.
"""

from .helpers import compose
from .helpers import fetch
from urllib.parse import urlencode

import json
import os


FAKE_MATOMO = "http://matomo:8000"
REAL_MATOMO = "http://matomo"
# The Matomo super user, see scripts/setup_matomo.py.
MATOMO_ADMIN = os.environ.get("MATOMO_ADMIN", "admin:matomo-admin")
URL_PREFIXES = {0: "http://", 1: "http://www.", 2: "https://", 3: "https://www."}


def as_int(value):
    return int(value) if value not in (None, "") else None


class FakeMatomo:
    real = False

    def __init__(self, port, settings):
        self.url = f"http://localhost:{port}"
        self.settings = settings

    def dimension(self, request, name):
        return request.get(f"dimension{self.settings[f'MATOMO_DIMENSION_{name}']}")

    def tracked(self, marker):
        requests = json.loads(fetch(f"{self.url}/_requests").body)
        return [
            self.record(request)
            for request in requests
            if marker in request.get("url", "")
        ]

    def record(self, request):
        chatbot = request.get("recMode") == "1"
        record = {
            "idsite": int(request["idsite"]),
            "mode": "chatbot" if chatbot else "visit",
            "url": request["url"],
            "download": request.get("download") == request["url"],
            "time": int(request["cdt"]),
        }
        if chatbot:
            record.update({
                "bot": None,
                "source": request.get("source"),
                "http_status": as_int(request.get("http_status")),
                "bytes": as_int(request.get("bw_bytes")),
                "duration": as_int(request.get("pf_srv")),
            })
        else:
            record.update({
                "category": self.dimension(request, "CATEGORY"),
                "cache": self.dimension(request, "CACHE"),
                "bot": self.dimension(request, "BOT"),
            })
        return record


class RealMatomo:
    real = True

    def __init__(self, port, settings):
        self.url = f"http://localhost:{port}"
        self.settings = settings
        login, password = MATOMO_ADMIN.split(":", 1)
        self.token = self.api(
            "UsersManager.createAppSpecificTokenAuth",
            userLogin=login,
            passwordConfirmation=password,
            description="stack tests",
        )["value"]
        self.version = self.api("API.getMatomoVersion")["value"]

    def api(self, method, **params):
        data = {"module": "API", "method": method, "format": "json", **params}
        if getattr(self, "token", None):
            data["token_auth"] = self.token
        response = fetch(
            f"{self.url}/index.php",
            method="POST",
            data=urlencode(data).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        result = json.loads(response.body)
        if isinstance(result, dict) and result.get("result") == "error":
            raise AssertionError(f"{method}: {result.get('message')}")
        return result

    def sql(self, query):
        """Run a query that selects one JSON_OBJECT per row."""
        output = compose(
            "exec", "-T", "db", "mariadb", "-umatomo", "-pmatomo", "matomo",
            "--batch", "--skip-column-names", "--raw", "-e", query,
        )  # fmt: skip
        return [json.loads(line) for line in output.splitlines() if line]

    def tracked(self, marker):
        return self.chatbot_requests(marker) + self.visits(marker)

    def chatbot_requests(self, marker):
        if not marker.isalnum():
            raise ValueError(f"Not a marker: {marker!r}")
        rows = self.sql(
            # The marker is checked above.
            "SELECT JSON_OBJECT("  # noqa: S608
            " 'idsite', b.idsite, 'time', UNIX_TIMESTAMP(b.server_time),"
            " 'bot', b.bot_name, 'status', b.http_status_code,"
            " 'bytes', b.response_size_bytes, 'duration', b.response_time_ms,"
            " 'source', b.source, 'url', a.name, 'prefix', a.url_prefix,"
            " 'type', a.type)"
            " FROM matomo_log_bot_request b"
            " JOIN matomo_log_action a ON a.idaction = b.idaction_url"
            f" WHERE a.name LIKE '%{marker}%'"
        )
        return [
            {
                "idsite": row["idsite"],
                "mode": "chatbot",
                "url": URL_PREFIXES.get(row["prefix"], "") + row["url"],
                # Matomo's Action::TYPE_DOWNLOAD
                "download": row["type"] == 3,
                "time": int(float(row["time"])),
                "bot": row["bot"],
                "source": row["source"],
                "http_status": row["status"],
                "bytes": row["bytes"],
                "duration": row["duration"],
            }
            for row in rows
        ]

    def ai_agents(self, marker):
        """The AI agents Matomo detected in the visits of the AI bots site."""
        if not marker.isalnum():
            raise ValueError(f"Not a marker: {marker!r}")
        rows = self.sql(
            # The marker is checked above.
            "SELECT DISTINCT JSON_OBJECT('agent', v.ai_agent_name)"  # noqa: S608
            " FROM matomo_log_visit v"
            " JOIN matomo_log_link_visit_action l ON l.idvisit = v.idvisit"
            " JOIN matomo_log_action a ON a.idaction = l.idaction_url"
            f" WHERE a.name LIKE '%{marker}%'"
        )
        return [row["agent"] for row in rows]

    def visits(self, marker):
        visits = self.api(
            "Live.getLastVisitsDetails",
            idSite=self.settings["MATOMO_BOT_SITE_ID"],
            period="day",
            date="today",
            segment=f"actionUrl=@{marker}",
            filter_limit="-1",
        )
        return [
            {
                "idsite": int(visit["idSite"]),
                "mode": "visit",
                "url": action["url"],
                "download": action["type"] == "download",
                "time": int(action["timestamp"]),
                "category": self.dimension(action, "CATEGORY"),
                "cache": self.dimension(action, "CACHE"),
                "bot": self.dimension(action, "BOT"),
            }
            for visit in visits
            for action in visit["actionDetails"]
            if marker in (action.get("url") or "")
        ]

    def dimension(self, action, name):
        return action.get(f"dimension{self.settings[f'MATOMO_DIMENSION_{name}']}")

    def system_setting(self, plugin, name):
        """A system setting of a plugin, None when the plugin is not there."""
        for settings in self.api("CorePluginsAdmin.getSystemSettings"):
            if settings["pluginName"] == plugin:
                for setting in settings["settings"]:
                    if setting["name"] == name:
                        return setting["value"]
        return None

    def bulk_track(self, requests, token):
        """Send tracking requests to Matomo's bulk API, return the response."""
        return fetch(
            f"{self.url}/matomo.php",
            method="POST",
            data=json.dumps({"requests": requests, "token_auth": token}).encode(),
            headers={"Content-Type": "application/json"},
        )


def matomo_for(base_url, port, settings):
    """The Matomo Plone tracks in, None when it is not one of the stack."""
    if base_url == FAKE_MATOMO:
        return FakeMatomo(port, settings)
    if base_url == REAL_MATOMO:
        return RealMatomo(port, settings)
    return None
