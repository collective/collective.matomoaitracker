"""Set up the real Matomo of the Docker stack, see docker-compose.matomo.yml.

Installs Matomo with its web installer, like a person would, and creates:

- site 1 "Plone" (the installer's first site) and site 2 "AI bots",
- the custom dimensions 1 to 3 of the AI bots site (action scope),
- the Matomo user "plone" with Write access to both sites, and a token for it,
  which is saved in the registry of the Plone site.

Run on the host by `make stack-start MATOMO_VERSION=<X.Y>`, with the standard
library only.  Running it again only adds what is missing, and saves a new
token in Plone.  The IDs match the defaults of the Plone service in
docker-compose.yml.
"""

from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import build_opener
from urllib.request import HTTPCookieProcessor
from urllib.request import HTTPRedirectHandler
from urllib.request import Request

import base64
import json
import os
import re
import subprocess
import sys
import time


ROOT = Path(__file__).parents[1]
MATOMO_URL = f"http://localhost:{os.environ.get('MATOMO_PORT', '8004')}"
PLONE_SITE_URL = f"http://localhost:{os.environ.get('PLONE_PORT', '8003')}/Plone"
PLONE_ADMIN = os.environ.get("PLONE_ADMIN", "admin:admin")
# The Matomo super user, also used by the stack tests (tests/stack/matomo.py).
MATOMO_ADMIN = os.environ.get("MATOMO_ADMIN", "admin:matomo-admin")
PLONE_USER = "plone"
PLONE_USER_PASSWORD = "plone-in-matomo"  # noqa: S105 - test stack only
# The Plone service's MATOMO_BOT_SITE_ID and MATOMO_DIMENSION_* defaults.
BOT_SITE_ID = 2
DIMENSIONS = {1: "AI bot category", 2: "Cache status", 3: "Bot name"}
SITE_URL = "http://localhost:8001"
TIMEOUT = 180


class SetupError(Exception):
    pass


def compose(*args, check=True):
    result = subprocess.run(  # noqa: S603 - fixed command, no shell
        ["docker", "compose", *args],  # noqa: S607 - docker from PATH
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if check and result.returncode:
        raise SetupError(f"docker compose {' '.join(args)}: {result.stderr.strip()}")
    return result


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Browser:
    """Requests with a session cookie, without following redirects."""

    def __init__(self):
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()), NoRedirects)

    def request(self, url, data=None, headers=None):
        """Return (status, Location header, body)."""
        body = urlencode(data).encode() if data is not None else None
        request = Request(url, data=body, headers=headers or {})  # noqa: S310
        try:
            with self.opener.open(request, timeout=60) as response:
                return response.status, None, response.read().decode()
        except HTTPError as error:
            return error.code, error.headers.get("Location"), error.read().decode()


def wait(description, ready):
    deadline = time.monotonic() + TIMEOUT
    while True:
        try:
            if ready():
                return
        except (OSError, URLError):
            pass
        if time.monotonic() > deadline:
            raise SetupError(f"Timed out waiting for {description}")
        time.sleep(2)


def is_installed():
    """Whether the installer finished.

    Matomo writes config.ini.php on the first visit, the installer adds the
    database and removes installation_in_progress when it is done.
    """
    config = "config/config.ini.php"
    return (
        compose(
            "exec",
            "-T",
            "matomo",
            "sh",
            "-c",
            f"grep -q '^\\[database\\]' {config}"
            f" && ! grep -q installation_in_progress {config}",
            check=False,
        ).returncode
        == 0
    )


def install():
    """Go through Matomo's web installer."""
    login, password = MATOMO_ADMIN.split(":", 1)
    browser = Browser()
    url = f"{MATOMO_URL}/index.php?module=Installation&action="
    steps = [
        ("welcome", None),
        ("systemCheck", None),
        (
            "databaseSetup",
            {
                "host": "db",
                "username": "matomo",
                "password": "matomo",
                "dbname": "matomo",
                "tables_prefix": "matomo_",
                "adapter": "PDO\\MYSQL",
                "schema": "Mariadb",
            },
        ),
        ("tablesCreation", None),
        (
            "setupSuperUser",
            {
                "login": login,
                "password": password,
                "password_bis": password,
                "email": "admin@example.com",
            },
        ),
        (
            "firstWebsiteSetup",
            {"siteName": "Plone", "url": SITE_URL, "timezone": "UTC", "ecommerce": "0"},
        ),
        ("trackingCode&site_idSite=1&site_name=Plone", None),
        # The installer's defaults, without downloading a GeoIP database.
        ("finished", {"anonymise_ip": "1"}),
    ]
    for step, form in steps:
        data = {**form, "submit": "Next"} if form is not None else None
        status, location, body = browser.request(url + step, data)
        # A form that was accepted redirects to the next step.
        expected = 302 if form is not None else 200
        if status != expected:
            errors = re.findall(r'class="alert alert-danger"[^>]*>\s*([^<]+)', body)
            raise SetupError(
                f"Matomo installer, {step}: HTTP {status} {location or ''} "
                f"{' '.join(e.strip() for e in errors)}"
            )
        print(f"Matomo installer: {step.split('&')[0]}")


def api(method, token=None, **params):
    """Call Matomo's reporting API, return its result."""
    data = {"module": "API", "method": method, "format": "json", **params}
    if token:
        data["token_auth"] = token
    status, _location, body = Browser().request(f"{MATOMO_URL}/index.php", data)
    result = json.loads(body)
    if status != 200 or (isinstance(result, dict) and result.get("result") == "error"):
        raise SetupError(f"{method}: HTTP {status} {body[:300]}")
    return result


def create_token(login, password, description):
    """A token of a user, created with the user's password."""
    return api(
        "UsersManager.createAppSpecificTokenAuth",
        userLogin=login,
        passwordConfirmation=password,
        description=description,
    )["value"]


def configure(token):
    """Create the AI bots site, its dimensions and the plone user."""
    _login, password = MATOMO_ADMIN.split(":", 1)
    site_ids = {int(i) for i in api("SitesManager.getAllSitesId", token)}
    if BOT_SITE_ID not in site_ids:
        new_id = api(
            "SitesManager.addSite", token, siteName="AI bots", **{"urls[]": SITE_URL}
        )["value"]
        if new_id != BOT_SITE_ID:
            raise SetupError(f"The AI bots site got ID {new_id}, not {BOT_SITE_ID}")
        print(f"Matomo: created site {new_id} AI bots")

    configured = {
        int(dimension["idcustomdimension"])
        for dimension in api(
            "CustomDimensions.getConfiguredCustomDimensions",
            token,
            idSite=BOT_SITE_ID,
        )
    }
    for dimension_id, name in DIMENSIONS.items():
        if dimension_id in configured:
            continue
        new_id = api(
            "CustomDimensions.configureNewCustomDimension",
            token,
            idSite=BOT_SITE_ID,
            name=name,
            scope="action",
            active="1",
        )["value"]
        if new_id != dimension_id:
            raise SetupError(f"Dimension {name} got ID {new_id}, not {dimension_id}")
        print(f"Matomo: created dimension {new_id} {name}")

    if not api("UsersManager.userExists", token, userLogin=PLONE_USER)["value"]:
        api(
            "UsersManager.addUser",
            token,
            userLogin=PLONE_USER,
            password=PLONE_USER_PASSWORD,
            email="plone@example.com",
            passwordConfirmation=password,
        )
        print(f"Matomo: created user {PLONE_USER}")
    api(
        "UsersManager.setUserAccess",
        token,
        userLogin=PLONE_USER,
        access="write",
        idSites=f"1,{BOT_SITE_ID}",
        passwordConfirmation=password,
    )


def update_cloud_ranges():
    """Load the cloud IP ranges, like Matomo's daily task does after installing.

    Matomo 6 blocks visits from cloud networks by default.  Matomo 5 has no
    TrackingSpamPrevention plugin unless it was installed.
    """
    has_plugin = compose(
        "exec", "-T", "matomo", "test", "-d", "plugins/TrackingSpamPrevention",
        check=False,
    ).returncode == 0  # fmt: skip
    if has_plugin:
        compose(
            "exec", "-T", "-u", "www-data", "matomo", "php", "console",
            "core:run-scheduled-tasks", "--force",
            "Piwik\\Plugins\\TrackingSpamPrevention\\Tasks.updateBlockedIpRanges",
        )  # fmt: skip
        print("Matomo: loaded the cloud IP ranges")


def save_token_in_plone(token):
    auth = "Basic " + base64.b64encode(PLONE_ADMIN.encode()).decode()
    headers = {"Accept": "application/json", "Authorization": auth}
    record = f"{PLONE_SITE_URL}/@registry/matomoaitracker.matomo_token_auth"
    wait("Plone", lambda: Browser().request(record, headers=headers)[0] == 200)
    request = Request(  # noqa: S310 - http URL of the stack
        f"{PLONE_SITE_URL}/@registry",
        data=json.dumps({"matomoaitracker.matomo_token_auth": token}).encode(),
        method="PATCH",
        headers={**headers, "Content-Type": "application/json"},
    )
    with build_opener().open(request, timeout=30) as response:
        if response.status != 204:
            raise SetupError(f"Saving the token in Plone: HTTP {response.status}")
    print("Plone: saved the token of the Matomo user plone")


def main():
    base_url = compose("exec", "-T", "plone", "printenv", "MATOMO_BASE_URL").stdout
    if base_url.strip() != "http://matomo":
        raise SetupError(
            f"Plone tracks in {base_url.strip()}: start the stack with "
            "MATOMO_VERSION=<X.Y>, see docker-compose.matomo.yml"
        )
    wait("Matomo", lambda: Browser().request(f"{MATOMO_URL}/index.php")[0] == 200)
    if not is_installed():
        install()
    login, password = MATOMO_ADMIN.split(":", 1)
    token = create_token(login, password, "stack setup")

    version = api("API.getMatomoVersion", token)["value"]
    expected = os.environ.get("MATOMO_VERSION", "")
    if not version.startswith(f"{expected}."):
        raise SetupError(
            f"Matomo {version} runs, not {expected}: the data volume has the files "
            "of another version. Remove it with: make stack-remove-data"
        )
    configure(token)
    update_cloud_ranges()
    save_token_in_plone(create_token(PLONE_USER, PLONE_USER_PASSWORD, "Plone"))
    print(f"Matomo {version} is ready on {MATOMO_URL}, login {login}")


if __name__ == "__main__":
    try:
        main()
    except SetupError as error:
        sys.exit(f"Setting up Matomo failed: {error}")
