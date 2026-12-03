"""Check the Matomo settings against Matomo, for the control panel."""

from json import dumps
from urllib.parse import urlencode

import requests
import time


TIMEOUT = 10
INFO = "info"
WARNING = "warning"
ERROR = "error"
# A tracking request Matomo discards with any token, see can_track.
TEST_USER_AGENT = "collective.matomoaitracker connection test"
TEST_URL = "https://collective.matomoaitracker.invalid/test-connection"
DAY = 24 * 3600
SPAM_PREVENTION = "TrackingSpamPrevention"
SPAM_PREVENTION_PAGE = (
    "Administration, System, General settings, TrackingSpamPrevention"
)


class MatomoAPIError(Exception):
    """Matomo's API could not be called or answered with an error."""


def post(settings, path, **kwargs):
    try:
        return requests.post(
            settings["base_url"] + path,
            timeout=TIMEOUT,
            allow_redirects=False,
            **kwargs,
        )
    except requests.RequestException as error:
        raise MatomoAPIError(f"Cannot reach Matomo: {error}") from error


def call_api(settings, method, **params):
    """Call a method of Matomo's reporting API, return its result."""
    response = post(
        settings,
        "index.php",
        # The token in the body: URLs end up in access logs.
        data={
            "module": "API",
            "method": method,
            "format": "json",
            "token_auth": settings["token_auth"],
            **params,
        },
    )
    try:
        result = response.json()
    except ValueError:
        result = None
    # Matomo answers errors with HTTP 200, or since Matomo 5 with HTTP 401
    # and 400, and says what is wrong.
    if isinstance(result, dict) and result.get("result") == "error":
        raise MatomoAPIError(result.get("message", "Unknown error"))
    if response.status_code != 200:
        raise MatomoAPIError(f"Matomo answered HTTP {response.status_code}")
    if result is None:
        raise MatomoAPIError("Matomo did not answer with JSON")
    return result


def can_track(settings, site_id):
    """Whether the token can track with the request time and client IP.

    Matomo needs a token with Write access for a request time of more than a
    day ago, and for the client IP.  It discards a request for its AI Chatbots
    report (recMode=1) from a User-Agent that is no AI chatbot: with Write
    access it counts the request as tracked, without it as invalid.  Nothing
    is stored either way.
    """
    request = {
        "idsite": site_id,
        "rec": "1",
        "send_image": "0",
        "recMode": "1",
        "url": TEST_URL,
        "ua": TEST_USER_AGENT,
        "cdt": str(int(time.time()) - 2 * DAY),
    }
    response = post(
        settings,
        "matomo.php",
        data=dumps({
            "requests": ["?" + urlencode(request)],
            "token_auth": settings["token_auth"],
        }),
        headers={"Content-Type": "application/json"},
    )
    if response.status_code in (401, 403):
        raise MatomoAPIError(f"Matomo refused the token (HTTP {response.status_code})")
    if response.status_code != 200:
        raise MatomoAPIError(f"Matomo answered HTTP {response.status_code}")
    try:
        result = response.json()
    except ValueError as error:
        raise MatomoAPIError("Matomo did not answer with JSON") from error
    if not isinstance(result, dict) or result.get("status") != "success":
        raise MatomoAPIError(f"Unexpected answer: {response.text[:200]}")
    return result.get("tracked") == 1


def check_connection(settings):
    """Check the settings against Matomo, return (level, message) tuples.

    level is INFO, WARNING or ERROR.
    """
    try:
        version = call_api(settings, "API.getMatomoVersion")
    except MatomoAPIError as error:
        return [(ERROR, str(error))]
    if isinstance(version, dict):
        version = str(version.get("value", "?"))
    results = [(INFO, f"Matomo {version}")]
    results.extend(check_sites(settings))
    if settings["bot_site_id"]:
        results.extend(check_dimensions(settings))
        results.extend(check_spam_prevention(settings, version))
    return results


def check_sites(settings):
    """Whether the sites exist, and the token can track in them."""
    results = []
    sites = [("Matomo Site ID", settings["site_id"])]
    if settings["bot_site_id"] and settings["bot_site_id"] == settings["site_id"]:
        # Set outside the control panel, which refuses it.
        results.append((
            ERROR,
            f"AI bots Site ID {settings['bot_site_id']} is the Matomo Site ID:"
            " crawler visits mix with the visits of people, use a separate site",
        ))
    elif settings["bot_site_id"]:
        sites.append(("AI bots Site ID", settings["bot_site_id"]))
    for label, site_id in sites:
        try:
            site = call_api(settings, "SitesManager.getSiteFromId", idSite=site_id)
            tracks = can_track(settings, site_id)
        except MatomoAPIError as error:
            results.append((ERROR, f"{label} {site_id}: {error}"))
            continue
        if tracks:
            results.append((INFO, f"{label} {site_id}: {site.get('name', '?')}"))
        else:
            results.append((
                ERROR,
                f"{label} {site_id}: {site.get('name', '?')}, but the token "
                "cannot track the time and client IP of the requests. Use a "
                "token of a user with Write access to the site, created with "
                "Write or Inherit access",
            ))
    return results


def check_dimensions(settings):
    """Whether the custom dimensions exist and are active."""
    dimensions = [
        (label, settings[key])
        for label, key in (
            ("Bot category dimension", "dimension_category"),
            ("Cache status dimension", "dimension_cache"),
            ("Bot name dimension", "dimension_bot"),
        )
        if settings[key]
    ]
    if not dimensions:
        return []
    try:
        configured = call_api(
            settings,
            "CustomDimensions.getConfiguredCustomDimensions",
            idSite=settings["bot_site_id"],
        )
    except MatomoAPIError as error:
        return [(ERROR, f"Custom dimensions of the AI bots site: {error}")]
    by_id = {
        str(dimension.get("idcustomdimension")): dimension
        for dimension in configured
        if isinstance(dimension, dict)
    }
    results = []
    for label, dimension_id in dimensions:
        dimension = by_id.get(str(dimension_id))
        if dimension is None:
            results.append((
                ERROR,
                f"{label} {dimension_id}: not found in the AI bots site",
            ))
        elif not dimension.get("active"):
            results.append((ERROR, f"{label} {dimension_id}: not active"))
        else:
            results.append((
                INFO,
                f"{label} {dimension_id}: {dimension.get('name')} "
                f"({dimension.get('scope')} scope)",
            ))
    return results


def major_version(version):
    major = version.split(".")[0]
    return int(major) if major.isdigit() else 0


def check_spam_prevention(settings, version):
    """Whether Matomo's tracking spam prevention drops AI crawler visits.

    AI crawlers mostly run in cloud networks.  Matomo leaves out their visits
    when it blocks cloud networks, and still answers that it tracked them.
    Its AI Chatbots report is not affected.
    """
    try:
        plugins = call_api(settings, "CorePluginsAdmin.getSystemSettings")
    except MatomoAPIError:
        # Only super users can read the settings.
        if major_version(version) >= 6:
            return [
                (
                    WARNING,
                    "The token cannot read Matomo's tracking spam prevention "
                    "settings, that needs a super user. Matomo 6 blocks "
                    "tracking requests from cloud networks by default, where "
                    "most AI crawlers run: their visits are then not tracked "
                    "in the AI bots site. Check the settings under "
                    f"{SPAM_PREVENTION_PAGE}.",
                )
            ]
        return []
    values = {
        setting.get("name"): setting.get("value")
        for plugin in plugins
        if isinstance(plugin, dict) and plugin.get("pluginName") == SPAM_PREVENTION
        for setting in plugin.get("settings", [])
        if isinstance(setting, dict)
    }
    if not values:
        return []
    blocked = []
    if values.get("block_clouds"):
        blocked.append('"Block traffic requests from Cloud provider IP ranges"')
    if values.get("cloud_blocking_mode") not in (None, "", "off"):
        blocked.append('"Block tracking requests from Cloud hosting providers"')
    results = []
    if blocked:
        results.append((
            WARNING,
            f"Matomo blocks tracking requests from cloud networks, where most "
            f"AI crawlers run: their visits are not tracked in the AI bots "
            f"site. Switch off {' and '.join(blocked)} under "
            f"{SPAM_PREVENTION_PAGE}.",
        ))
    if values.get("max_actions_allowed"):
        results.append((
            WARNING,
            f"Matomo blocks the IP address of a visit with more than "
            f"{values['max_actions_allowed']} actions for up to 24 hours: "
            f'AI crawlers make more requests. Set "Max actions to record per '
            f'visit" to 0 under {SPAM_PREVENTION_PAGE}.',
        ))
    if not results:
        results.append((
            INFO,
            "Matomo's tracking spam prevention does not block AI crawlers",
        ))
    return results
