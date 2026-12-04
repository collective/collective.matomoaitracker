# Classify AI bot requests for collective.matomoaitracker.
#
# Include this file at the top level of your VCL, after `import std;`, and
# call its subroutines from your own:
#
#     import std;
#     include "matomoaitracker.vcl";
#
#     sub vcl_recv {
#         # After setting the client IP, before anything that may return.
#         call matomoaitracker_recv;
#         ...
#     }
#
#     sub vcl_backend_fetch {
#         call matomoaitracker_backend_fetch;
#         ...
#     }
#
# Nothing here makes HTTP calls: the category is written to the Varnish log as
# `ai-bot:<category>`, where varnishncsa picks it up (see varnishncsa/).
# The bot lists must match src/collective/matomoaitracker/bots.py.

sub matomoaitracker_recv {
    # Never trust a classification sent by the client.
    unset req.http.X-AI-Bot;

    if (req.http.User-Agent ~ "(?i)(Claude-User|ChatGPT-User|Perplexity-User|MistralAI-User|Gemini-Deep-Research|Google-NotebookLM|Google-GeminiNotebook)") {
        set req.http.X-AI-Bot = "user";
    } elsif (req.http.User-Agent ~ "(?i)(Claude-SearchBot|OAI-SearchBot|PerplexityBot|YouBot)") {
        set req.http.X-AI-Bot = "search";
    } elsif (req.http.User-Agent ~ "(?i)(ClaudeBot|GPTBot|CCBot|Meta-ExternalAgent|Bytespider|Amazonbot|DeepSeekBot|cohere-ai|AI2Bot|Diffbot)") {
        set req.http.X-AI-Bot = "training";
    } elsif (req.http.User-Agent ~ "(?i)(Agent-NovaAct)") {
        set req.http.X-AI-Bot = "agent";
    } elsif (req.http.Signature-Agent) {
        # AI agents browsing with a real browser sign their requests (Web Bot
        # Auth).  The signature is not checked, like the User-Agent.
        set req.http.X-AI-Bot = "agent";
    }

    if (req.http.X-AI-Bot) {
        # Log records cannot be forged by clients, unlike request headers.
        std.log("ai-bot:" + req.http.X-AI-Bot);
    }

    # The tracking endpoint is only for the shipper, which calls Plone directly.
    if (req.url ~ "(?i)/@@matomoaitracker") {
        return (synth(404));
    }
}

sub matomoaitracker_backend_fetch {
    # The classification is only for the Varnish log, not for the backend.
    unset bereq.http.X-AI-Bot;
}
