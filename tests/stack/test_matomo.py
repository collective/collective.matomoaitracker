"""How Matomo's own settings and tokens affect the tracking.

These are about Matomo, not about the add-on: they show what a real Matomo
does with what Plone sends, with the defaults of a new installation.
"""

from .helpers import new_marker
from .matomo import MATOMO_ADMIN
from urllib.parse import urlencode

import json
import pytest
import time


# In GPTBot's published IP ranges (https://openai.com/gptbot.json), in Azure.
CLOUD_IP = "20.171.206.10"
# The Matomo user of Plone, see scripts/setup_matomo.py.
PLONE_USER = ("plone", "plone-in-matomo")
VIEWER = ("stacktest-viewer", "stacktest-viewer-password")


def blocks_clouds(matomo):
    """Whether Matomo excludes visits from cloud networks.

    Matomo 6 has the TrackingSpamPrevention plugin in core, and blocks clouds
    by default on new installations.
    """
    if not matomo.real:
        return False
    return bool(matomo.system_setting("TrackingSpamPrevention", "block_clouds"))


def test_crawler_visits_from_cloud_networks(stack):
    """AI bots mostly crawl from cloud networks."""
    marker = new_marker()

    stack.get(
        marker,
        user_agent="Claude-User/1.0",
        # Nearest to the proxies, which have private addresses: the client IP.
        headers={"X-Forwarded-For": CLOUD_IP},
    )

    # The chatbot request is tracked: spam prevention only checks visits.
    # Plone sends the visit in the same batch.
    assert stack.wait_tracked(marker, 1)
    time.sleep(2)
    tracked = stack.tracked(marker)
    if blocks_clouds(stack.matomo):
        # Excluded without an error: Plone counts it as tracked.
        assert stack.summary(tracked) == [stack.expected("user")[0]]
    else:
        assert stack.summary(tracked) == stack.expected("user")


@pytest.fixture(scope="module")
def tokens(stack):
    """Tokens without Write access: of a user with View access, and with
    Matomo 6 a token with View access of a user with Write access."""
    matomo = stack.matomo
    if not matomo.real:
        pytest.skip("Tests a real Matomo")
    _login, admin_password = MATOMO_ADMIN.split(":", 1)
    sites = f"{stack.settings['MATOMO_SITE_ID']},{stack.settings['MATOMO_BOT_SITE_ID']}"
    login, password = VIEWER
    if not matomo.api("UsersManager.userExists", userLogin=login)["value"]:
        matomo.api(
            "UsersManager.addUser",
            userLogin=login,
            password=password,
            email="viewer@example.com",
            passwordConfirmation=admin_password,
        )
    matomo.api(
        "UsersManager.setUserAccess",
        userLogin=login,
        access="view",
        idSites=sites,
        passwordConfirmation=admin_password,
    )
    tokens = {"user with View access": create_token(matomo, *VIEWER)}
    if int(matomo.version.split(".")[0]) >= 6:
        tokens["token with View access"] = create_token(
            matomo, *PLONE_USER, accessLevel="view"
        )
    return tokens


def create_token(matomo, login, password, **params):
    """Create a token like a user does, without the admin's token."""
    admin_token, matomo.token = matomo.token, None
    try:
        return matomo.api(
            "UsersManager.createAppSpecificTokenAuth",
            userLogin=login,
            passwordConfirmation=password,
            description="stack tests",
            **params,
        )["value"]
    finally:
        matomo.token = admin_token


@pytest.mark.parametrize("kind", ["user with View access", "token with View access"])
def test_tracking_without_write_access(stack, tokens, kind):
    """Matomo needs Write access for the client IP and old request times.

    It counts such requests as invalid, it does not refuse the batch: Plone
    reports them as rejected.
    """
    if kind not in tokens:
        pytest.skip(f"Matomo {stack.matomo.version} has no token access levels")
    marker = new_marker()
    now = int(time.time())
    common = {"rec": "1", "send_image": "0", "url": f"http://localhost/?m={marker}"}
    requests = [
        # An AI bots site visit with the client IP: needs Write access.
        {
            **common,
            "idsite": stack.settings["MATOMO_BOT_SITE_ID"],
            "bots": "1",
            "ua": "GPTBot/1.1",
            "cdt": str(now),
            "cip": "192.0.2.1",
        },
        # A request of more than a day ago: needs Write access.
        {
            **common,
            "idsite": stack.settings["MATOMO_BOT_SITE_ID"],
            "bots": "1",
            "ua": "GPTBot/1.1",
            "cdt": str(now - 30 * 3600),
        },
        # A recent AI chatbot request: needs no token.
        {
            **common,
            "idsite": stack.settings["MATOMO_SITE_ID"],
            "recMode": "1",
            "ua": "Claude-User/1.0",
            "cdt": str(now),
        },
    ]

    response = stack.matomo.bulk_track(
        ["?" + urlencode(request) for request in requests], tokens[kind]
    )

    assert response.status == 200
    result = json.loads(response.body)
    assert result["status"] == "success"
    assert (result["tracked"], result["invalid"]) == (1, 2)


@pytest.fixture
def token_in_plone(stack):
    """Save another Matomo token in Plone, restored afterwards."""
    record = "matomoaitracker.matomo_token_auth"
    original = stack.registry_get(record)
    yield lambda token: stack.registry_set({record: token})
    stack.registry_set({record: original})


def messages(results, level):
    return [text for result_level, text in results if result_level == level]


def test_connection(stack):
    results = stack.check_connection()

    assert messages(results, "error") == []
    info = messages(results, "info")
    assert info[0].startswith("Matomo ")
    assert any(text.startswith("Matomo Site ID 1: ") for text in info)
    assert any(text.startswith("AI bots Site ID 2: ") for text in info)
    for dimension in ("Bot category", "Cache status", "Bot name"):
        assert any(text.startswith(f"{dimension} dimension ") for text in info)
    warnings = messages(results, "warning")
    if stack.matomo.real and int(stack.matomo.version.split(".")[0]) >= 6:
        # The token of Plone is not a super user's.
        [warning] = warnings
        assert "cannot read Matomo's tracking spam prevention settings" in warning
    else:
        assert warnings == []


@pytest.mark.parametrize("kind", ["user with View access", "token with View access"])
def test_connection_without_write_access(stack, tokens, token_in_plone, kind):
    if kind not in tokens:
        pytest.skip(f"Matomo {stack.matomo.version} has no token access levels")
    token_in_plone(tokens[kind])

    errors = messages(stack.check_connection(), "error")

    assert [error.split(":")[0] for error in errors] == [
        "Matomo Site ID 1",
        "AI bots Site ID 2",
    ]
    for error in errors:
        assert "but the token cannot track the time and client IP" in error


def test_connection_as_super_user(stack, token_in_plone):
    if not stack.matomo.real:
        pytest.skip("Tests a real Matomo")
    token_in_plone(stack.matomo.token)

    warnings = messages(stack.check_connection(), "warning")

    if blocks_clouds(stack.matomo):
        [warning] = warnings
        assert "Matomo blocks tracking requests from cloud networks" in warning
        assert "Block traffic requests from Cloud provider IP ranges" in warning
    else:
        assert warnings == []
