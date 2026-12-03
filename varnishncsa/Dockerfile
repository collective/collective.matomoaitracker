# syntax=docker/dockerfile:1
# varnishncsa for collective.matomoaitracker: writes every AI bot request
# Varnish delivers as a JSON line to /var/log/varnish/ai-bots.log, for the
# shipper, and rotates that file once a day (see entrypoint.sh).
#
# Needs Varnish's working directory (/var/lib/varnish/varnishd) shared with the
# varnish container, and the same Varnish version (major.minor) as varnishd to
# read its shared memory log.  Published for each release as
# ghcr.io/collective/matomoaitracker-varnishncsa:<release>-varnish<X.Y>; for
# another version build it with --build-arg VARNISH_VERSION=<X.Y>.
ARG VARNISH_VERSION=9.1
FROM varnish:${VARNISH_VERSION}

USER root
RUN mkdir -p /var/log/varnish && chown varnish:varnish /var/log/varnish
COPY ai-bots.format /etc/varnish/ai-bots.format
COPY --chmod=755 entrypoint.sh /usr/local/bin/varnishncsa-ai-bots
USER varnish

ENTRYPOINT ["/usr/local/bin/varnishncsa-ai-bots"]
