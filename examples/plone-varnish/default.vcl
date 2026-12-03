# default.vcl of a Classic UI site with plone-varnish and collective.matomoaitracker,
# used by docker-compose.yml next to it.  The classic example of plone-varnish
# (https://github.com/zestsoftware/plone-varnish, example/classic), plus the calls of
# matomoaitracker.vcl, marked with "AI bots":
#
#     client → Traefik :80 (entrypoint web) → Varnish
#            → Traefik :8000 (entrypoint internal, VirtualHostMonster rewrite)
#            → Plone
#
# matomoaitracker.vcl is the add-on's varnish/matomoaitracker.vcl: plone-varnish 1.2.0
# and later has it, of the release in its label io.github.collective.matomoaitracker.version.
# Use the same release of the add-on and the images.  This example mounts the one of
# this checkout over it.
vcl 4.1;

include "plone/client.vcl";
include "plone/protection.vcl";
include "plone/caching.vcl";
# AI bots.
include "matomoaitracker.vcl";

backend traefik {
    .host = "traefik";
    .port = "8000";
    .connect_timeout = 2s;
    .first_byte_timeout = 300s;
    .between_bytes_timeout = 60s;
}

# The proxies between the client and Varnish: here only Traefik, at its fixed
# address in docker-compose.yml.
acl plone_proxies {
    "172.31.235.10";
}

sub plone_strip_proxies {
    # Traefik.
    call plone_strip_proxy;
}

# The containers of the stack, which send PURGE and BAN directly.
acl plone_purge {
    "localhost";
    "172.31.235.0"/24;
}

sub vcl_recv {
    set req.backend_hint = traefik;
    call plone_detect_client_ip;
    # AI bots: after the client IP is known, and before the blocks, so that AI bots
    # asking for junk are tracked too.  Blocks @@matomoaitracker from the outside.
    call matomoaitracker_recv;
    call plone_block_junk;
    call plone_recv;
}

sub vcl_miss {
    call plone_ratelimit;
}

sub vcl_pass {
    call plone_ratelimit;
}

sub vcl_pipe {
    call plone_forward_client_ip;
}

sub vcl_backend_fetch {
    # AI bots: the classification is not sent to Plone.
    call matomoaitracker_backend_fetch;
    call plone_forward_client_ip;
}

sub vcl_backend_response {
    call plone_backend_response;
}

sub vcl_deliver {
    call plone_deliver;
}

sub vcl_synth {
    call plone_synth;
}
