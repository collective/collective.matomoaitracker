# syntax=docker/dockerfile:1
# The shipper of collective.matomoaitracker: sends the AI bot requests that
# varnishncsa logs to @@matomoaitracker of Plone.  Configured with environment
# variables, see `matomo-ai-shipper --help`: at least MATOMO_AI_PLONE_URL,
# MATOMO_AI_USERNAME and MATOMO_AI_PASSWORD (or MATOMO_AI_PASSWORD_FILE).
# Published for each release as ghcr.io/collective/matomoaitracker-shipper.
FROM python:3.15-slim

RUN useradd --system --uid 1000 shipper \
    && mkdir -p /var/lib/matomo-ai-shipper \
    && chown shipper /var/lib/matomo-ai-shipper

COPY --chmod=755 matomo_ai_shipper.py /usr/local/bin/matomo-ai-shipper

ENV MATOMO_AI_VERBOSE=true

USER shipper

# The log of varnishncsa in /var/log/varnish, the position in
# /var/lib/matomo-ai-shipper: mount volumes on both.
CMD ["matomo-ai-shipper"]
