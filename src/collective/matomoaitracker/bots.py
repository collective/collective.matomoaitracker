"""Known AI bots and their category.

``varnish/matomoaitracker.vcl`` classifies requests with the same lists; a test
checks that both stay in sync.
"""

import re


# Fetches a page on behalf of a user asking an AI assistant something.
USER = "user"
# Crawls for an AI search index.
SEARCH = "search"
# Crawls for training data.
TRAINING = "training"
# Browses with a real browser for a user, with a browser User-Agent.  Known by
# its User-Agent, or by the Signature-Agent header of Web Bot Auth.
AGENT = "agent"

CATEGORIES = (USER, SEARCH, TRAINING, AGENT)

BOTS = {
    USER: (
        "Claude-User",
        "ChatGPT-User",
        "Perplexity-User",
        "MistralAI-User",
        "Gemini-Deep-Research",
        "Google-NotebookLM",
        # Former name of Google-NotebookLM.
        "Google-GeminiNotebook",
    ),
    SEARCH: (
        "Claude-SearchBot",
        "OAI-SearchBot",
        "PerplexityBot",
        "YouBot",
    ),
    TRAINING: (
        "ClaudeBot",
        "GPTBot",
        "CCBot",
        "Meta-ExternalAgent",
        "Bytespider",
        "Amazonbot",
        "DeepSeekBot",
        "cohere-ai",
        "AI2Bot",
        "Diffbot",
    ),
    AGENT: (
        # Amazon Nova Act appends " Agent-NovaAct/<version>" to a browser's.
        "Agent-NovaAct",
    ),
}

# Bot name of signed agents whose Signature-Agent has no host name.
SIGNED_AGENT = "Signed agent"
# The host name in the URL of a Signature-Agent, like "https://chatgpt.com".
SIGNATURE_AGENT_HOST = re.compile(r"https?://([a-z0-9.-]{1,253})", re.IGNORECASE)


def classify(user_agent, signature_agent=None):
    """Return ``(bot_name, category)`` for a request, or ``None``.

    Categories are checked in the order of ``CATEGORIES``, like the VCL does.
    Other requests with a Signature-Agent header are signed agents: their bot
    name is the host name in it, like ``chatgpt.com``.
    """
    lowered = (user_agent or "").lower()
    for category in CATEGORIES:
        for name in BOTS[category]:
            if name.lower() in lowered:
                return name, category
    if signature_agent:
        host = SIGNATURE_AGENT_HOST.search(signature_agent)
        return (host.group(1).lower() if host else SIGNED_AGENT), AGENT
    return None
