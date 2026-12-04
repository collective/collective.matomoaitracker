"""AI bot requests arrive in Matomo once, in the right category."""

from .helpers import BROWSER
from .helpers import new_marker
from collective.matomoaitracker.bots import BOTS

import base64
import pytest
import time


ALL_BOTS = [(bot, category) for category, bots in BOTS.items() for bot in bots]
# AI chatbots that a real Matomo stores under another name.
MATOMO_CHATBOT_NAMES = {"Google-GeminiNotebook": "Google-NotebookLM"}
# AI agents as Matomo's AIAgents plugin names them.
MATOMO_AI_AGENTS = {"Agent-NovaAct": "NovaAct", "chatgpt.com": "ChatGPT"}
CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140.0.0.0 Safari/537.36"
# Web Bot Auth headers as ChatGPT's agent sends them.  Neither Varnish nor
# Matomo checks the signature.
SIGNED = {
    "Signature": "sig1=:c2lnbmF0dXJl:",
    "Signature-Input": (
        'sig1=("@authority" "signature-agent");created=1791100000;'
        'keyid="test";tag="web-bot-auth"'
    ),
    "Signature-Agent": '"https://chatgpt.com"',
}


@pytest.fixture(scope="module")
def bot_requests(stack, caching_policy):
    """Request a page as every bot at once, return the marker per bot.

    Sending them together lets the shipper deliver them in one batch,
    instead of one test after the other waiting for the shipper.
    """
    markers = {}
    for bot, _category in ALL_BOTS:
        markers[bot] = new_marker()
        response = stack.get(
            markers[bot], user_agent=f"Mozilla/5.0 (compatible; {bot}/1.0)"
        )
        assert response.status == 200, f"{bot} got {response.status}"
    return markers


@pytest.mark.parametrize("bot,category", ALL_BOTS)
def test_bot_is_tracked(stack, bot_requests, bot, category):
    tracked = stack.wait_tracked(bot_requests[bot], len(stack.expected(category)))

    assert stack.summary(tracked) == stack.expected(category)
    [visit] = [record for record in tracked if record["mode"] == "visit"]
    assert visit["bot"] == bot
    if stack.matomo.real and category == "user":
        # Matomo detected the AI chatbot from the User-Agent Plone sent.
        [chatbot] = [record for record in tracked if record["mode"] == "chatbot"]
        assert chatbot["bot"] == MATOMO_CHATBOT_NAMES.get(bot, bot)
    if stack.matomo.real and category == "agent":
        assert stack.matomo.ai_agents(bot_requests[bot]) == [MATOMO_AI_AGENTS[bot]]


def test_signed_agent_is_tracked(stack, caching_policy):
    marker = new_marker()

    stack.get(marker, user_agent=CHROME, headers=SIGNED)

    tracked = stack.wait_tracked(marker, 1)
    assert stack.summary(tracked) == stack.expected("agent")
    assert tracked[0]["bot"] == "chatgpt.com"
    if stack.matomo.real:
        # Matomo's AI agent reports know it from the signature headers.
        assert stack.matomo.ai_agents(marker) == ["ChatGPT"]


def test_user_agent_match_is_case_insensitive(stack, caching_policy):
    marker = new_marker()

    stack.get(marker, user_agent="Mozilla/5.0 (compatible; claudebot/1.0)")

    assert stack.summary(stack.wait_tracked(marker, 1)) == stack.expected("training")


def test_cache_hits_are_tracked(stack, caching_policy):
    caching_policy.require_caching()
    marker = new_marker()

    stack.get(marker, user_agent="ClaudeBot/1.0")
    stack.get(marker, user_agent="ClaudeBot/1.0")

    assert stack.summary(stack.wait_tracked(marker, 2)) == sorted(
        stack.expected("training", "miss") + stack.expected("training", "hit")
    )


def test_tracked_url_and_time(stack, caching_policy):
    marker = new_marker()
    sent = time.time()

    stack.get(
        marker,
        path="/some/page",
        user_agent="GPTBot/1.1",
    )

    [record] = stack.wait_tracked(marker, 1)
    # MATOMO_AI_SCHEME of the shipper in docker-compose.yml.
    assert record["url"] == (
        f"http://localhost:{stack.varnish_port}/some/page?marker={marker}"
    )
    # The time of the request, not of shipping it.
    assert int(sent) <= record["time"] <= sent + 2


def test_chatbot_request_details(stack, caching_policy):
    marker = new_marker()

    response = stack.get(marker, user_agent="Claude-User/1.0")

    tracked = stack.wait_tracked(marker, 2)
    [chatbot] = [record for record in tracked if record["mode"] == "chatbot"]
    assert chatbot["source"] == "Varnish"
    assert chatbot["http_status"] == response.status
    assert chatbot["bytes"] > 0
    assert chatbot["duration"] is not None


@pytest.mark.parametrize(
    "user_agent,headers",
    [
        (BROWSER, {}),
        ("", {}),
        # A browser cannot make itself count as a bot.
        (BROWSER, {"X-AI-Bot": "user"}),
        (BROWSER, {"Signature": "sig1=:c2ln:"}),
    ],
    ids=[
        "browser",
        "no user agent",
        "browser sending X-AI-Bot",
        "signature without Signature-Agent",
    ],
)
def test_not_tracked(stack, caching_policy, user_agent, headers):
    marker = new_marker()
    sent_after = new_marker()

    stack.get(marker, user_agent=user_agent, headers=headers)
    # Once a bot request sent afterwards arrived, this one would have too.
    stack.get(sent_after, user_agent="GPTBot/1.1")

    assert stack.wait_tracked(sent_after, 1)
    assert stack.tracked(marker) == []


@pytest.fixture(scope="module")
def pdf_file(stack):
    """A PDF file in the Plone site, removed afterwards."""
    name = f"{new_marker()}.pdf"
    response = stack.plone_api(
        "POST",
        payload={
            "@type": "File",
            "id": name,
            "title": "Test PDF",
            "file": {
                "data": base64.b64encode(b"%PDF-1.4 test").decode(),
                "encoding": "base64",
                "filename": name,
                "content-type": "application/pdf",
            },
        },
    )
    assert response.status == 201, f"Creating the PDF: {response.status}"
    yield f"/{name}/@@download/file"
    stack.plone_api("DELETE", f"/{name}")


def test_documents_are_tracked_as_downloads(stack, caching_policy, pdf_file):
    marker = new_marker()

    response = stack.get(marker, path=pdf_file, user_agent="Claude-User/1.0")
    assert response.headers["Content-Type"] == "application/pdf"

    tracked = stack.wait_tracked(marker, 2)
    assert stack.summary(tracked) == stack.expected("user")
    url = f"{stack.varnish_url}{pdf_file}?marker={marker}"
    for record in tracked:
        assert record["download"]
        assert record["url"] == url


def test_pages_are_not_downloads(stack, caching_policy):
    marker = new_marker()

    stack.get(marker, user_agent="GPTBot/1.1")

    [record] = stack.wait_tracked(marker, 1)
    assert not record["download"]


@pytest.mark.parametrize(
    "path", ["/++plone++static/plone.css", "/logo.png/@@images/image/thumb"]
)
def test_resources_of_pages_are_not_tracked(stack, caching_policy, path):
    marker = new_marker()
    sent_after = new_marker()

    stack.get(marker, path=path, user_agent="GPTBot/1.1")
    # Once a bot request sent afterwards arrived, this one would have too.
    stack.get(sent_after, user_agent="GPTBot/1.1")

    assert stack.wait_tracked(sent_after, 1)
    assert stack.tracked(marker) == []
