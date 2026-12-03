# The same Varnish version as the varnishncsa image, see varnishncsa/Dockerfile.
ARG VARNISH_VERSION=9.1
FROM varnish:${VARNISH_VERSION}

COPY default.vcl matomoaitracker.vcl /etc/varnish/
