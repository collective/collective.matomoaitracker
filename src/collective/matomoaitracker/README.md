# collective.matomoaitracker

[![CI](https://github.com/collective/collective-matomoaitracker/actions/workflows/main.yml/badge.svg)](https://github.com/collective/collective-matomoaitracker/actions/workflows/main.yml)

A Plone addon for server-side tracking of AI chatbot requests in Matomo.

## Features 🚀

- Tracks AI bot requests in Matomo, including requests Varnish serves from its cache.
- Adds no work to the request path: Varnish only writes the bot category to its log.
- Sends AI assistants (Claude-User, ChatGPT-User, ...) to Matomo's AI Chatbots report.
- Optionally tracks every AI bot request, including search and training crawlers, as a
  visit in a separate Matomo site, with the bot category, the cache status and the bot
  name as custom dimensions. Matomo's AI Assistants reports leave crawlers out; this
  site shows which crawlers cause load peaks, and how much of it reached Plone.
- Tracks AI agents that browse with a real browser, like ChatGPT's agent, in that site
  too, for Matomo's AI agent reports.
- Only tracks pages and documents, not the images, styles and scripts of pages: the
  excluded URLs can be changed in the control panel.
- Tracks documents, like PDFs, as downloads.
- Delays tracking during a Plone or Matomo outage instead of losing it.

## Installation 🔧

Clone the repository and install the addon development environment:

```shell
git clone git@github.com:collective/collective-matomoaitracker.git
cd collective-matomoaitracker
make install
```

The addon can also be added to an existing Plone project as a Python dependency. Install it through that project's normal dependency workflow, then activate the `collective.matomoaitracker:default` profile.

## How it works ⚙️

```text
Varnish ──(VCL_Log ai-bot:<category>)──> varnishncsa ──> /var/log/varnish/ai-bots.log
                                                                │
Matomo <── bulk tracking API ── Plone @@matomoaitracker <── shipper (batches, retries)
```

1. [`varnish/matomoaitracker.vcl`](../../../varnish/matomoaitracker.vcl) classifies the
   request in `vcl_recv` as `user`, `search`, `training` or `agent`, and logs it with
   `std.log("ai-bot:<category>")`. A log record cannot be faked by clients, unlike a
   request header. See [AI agents](#ai-agents-) for `agent`.
2. varnishncsa writes every logged AI bot request as a JSON line, with time, client IP,
   URL, status, size, content type, duration, cache status (`Varnish:handling`),
   User-Agent, referrer and the Web Bot Auth headers
   ([`varnishncsa/ai-bots.format`](../../../varnishncsa/ai-bots.format)).
3. The shipper ([`shipper/matomo_ai_shipper.py`](../../../shipper/matomo_ai_shipper.py),
   standard library only) follows that file and POSTs batches to `@@matomoaitracker`.
   It keeps its position in a small state file and only moves forward once Plone
   accepted a batch, so outages delay tracking. A batch can be sent twice when the
   shipper stops between sending and saving its position.
4. `@@matomoaitracker` checks the requests against the bot list in
   [`bots.py`](bots.py) and forwards them to Matomo's bulk tracking API, with `cdt` set
   to the time of the request. Requests for excluded URLs are skipped, and responses
   with a document content type (not a page, like `application/pdf`) are sent as
   downloads:
   - `user`: to the Matomo site, as bot request (`recMode=1`, `source=Varnish`), shown in
     the AI Chatbots report with status, size and duration. Matomo only stores AI
     assistants there.
   - every category, when an AI bots site is configured: as a visit (`bots=1`) with the
     client IP, referrer, duration (Matomo's Performance report), and the custom
     dimensions. `agent` requests also get their Web Bot Auth headers as `ai_s`, `ai_si`
     and `ai_sa`.

### AI agents 🤖

AI agents that browse with a real browser for a user, like ChatGPT's agent, send a
browser User-Agent. Varnish knows them as `agent` by:

- a `Signature-Agent` header: these agents sign their requests with
  [Web Bot Auth](https://datatracker.ietf.org/wg/webbotauth/about/) (`Signature`,
  `Signature-Input` and `Signature-Agent`). The bot name is the host name in
  `Signature-Agent`, like `chatgpt.com`.
- their User-Agent, for agents that mark it, like Amazon Nova Act (`Agent-NovaAct`).

Bots known by their User-Agent keep their category when they also sign their requests.
Agents are only tracked in the AI bots site. Matomo 5.14 and later show them in their
AI agent reports (*Visitors* > *AI Agents*) of that site: ChatGPT by its Web Bot Auth
headers, which Plone passes on, and Nova Act by its User-Agent.

Neither Varnish nor Matomo checks the signature, they only look at the headers. Like a
User-Agent, anyone can send them: a browser that sends a `Signature-Agent` header is
tracked as an AI agent.

## Configuration 🔧

In the **Matomo AI Chatbot Tracking** control panel:

- **Track AI bots**: switch tracking off and on. While it is off, AI bot requests are
  dropped, not tracked later. The `MATOMO_AI_TRACKING_ENABLED` environment variable of
  Plone overrides it (`true` or `false`, any other value is `false`), and the control
  panel then shows it read-only. Use it when a production database is copied to test
  environments that should not track.
- **Matomo Base URL** and **Matomo Site ID**.
- **Matomo AI bots Site ID** (optional): a separate site for all AI bot requests. Create
  a new site for it in Matomo: crawler requests count as visits, and in the Matomo site
  they would mix with the visits of people, raising the visits, lowering the time on the
  site and changing the most visited pages. The control panel refuses the Matomo Site
  ID here, and **Test connection** reports it when it was set otherwise. There is no
  default: site IDs belong to the Matomo installation, and another ID may be another
  website there.
- **Categories tracked in the AI bots site**: AI assistants, search crawlers, training
  crawlers and AI agents, all by default. Updating from version 1.0 adds AI agents when
  all other categories were chosen.
- **Bot category dimension ID**, **Cache status dimension ID** and **Bot name dimension
  ID** (optional): custom dimensions of the AI bots site, create them in Matomo first.
  Action scope works best: a crawler's requests are grouped in a few long visits.

To see crawler load in the AI bots site, use the actions (page views) per hour rather
than the visits, broken down by the bot name and cache status dimensions: misses and
passes are the requests that reached Plone.
- **Excluded URLs**: regular expressions for URL paths that are not tracked. By default
  Plone's resources (`++resource++`, `++plone++`, `++theme++`, `@@images`) and files like
  styles, scripts, images and fonts.

**Test connection** checks the saved settings against Matomo: whether the sites exist
for the token and the token can track in them, whether the custom dimensions exist and
are active, and whether Matomo's tracking spam prevention blocks AI crawlers. It sends
one tracking request per site that Matomo discards, nothing is stored.

Above the settings, **Tracking status** shows when the shipper last delivered a batch,
how many tracking requests were sent, rejected by Matomo or not tracked, and the last
error. It is kept in memory: it counts what the Zope instance showing the control panel
handled since it started.

**Matomo token**: create an auth token in Matomo under *Personal* > *Security* for a
user with Write access to the sites, and paste it. Matomo 6 asks for the token's own
access level: choose *Write* or *Inherit*, a token with *View* access cannot track.
Matomo needs it for the original request time and the client IP: without Write access
it rejects the requests of the AI bots site, and of AI assistants when they are
delivered more than a day late. The token is never shown again, not even in the page
source: leave the field empty to keep it, or use **Remove token**. It is stored in the
Plone registry, which only Managers and Site Administrators can read. To keep it out
of the database, set the `MATOMO_AI_TOKEN_AUTH` environment variable of Plone instead:
it overrides the stored token.

### Matomo's tracking spam prevention

Matomo 6 has tracking spam prevention built in, and Matomo 5 has it as the
TrackingSpamPrevention plugin. Two of its settings, under *Administration* > *System* >
*General settings* > *TrackingSpamPrevention*, leave out visits of AI crawlers in the
AI bots site, while Matomo still answers that it tracked them. The AI Chatbots report is
not affected.

- **Block traffic requests from Cloud provider IP ranges** and **Block tracking requests
  from Cloud hosting providers**: AI crawlers mostly run in cloud networks. Matomo 6
  switches these on for new installations, and when updating a Matomo 5 that never had
  the plugin. Switch them off for the AI bots site to work; this applies to all sites of
  the Matomo installation.
- **Max actions to record per visit**: keep it at `0`, otherwise Matomo blocks the IP
  address of a crawler for up to 24 hours once it made more requests.

**Test connection** reports these settings when the token is a super user's, and
otherwise reminds you to check them with Matomo 6.

Submitting requests to `@@matomoaitracker` needs the permission
`collective.matomoaitracker: Submit tracking events`. Create a user for the shipper with
the **Matomo AI Tracker** role, which only has this permission.

## Varnish integration 🧊

Include [`varnish/matomoaitracker.vcl`](../../../varnish/matomoaitracker.vcl) at the
top level of your VCL, after `import std;`, and call its subroutines from yours:

```vcl
import std;
include "matomoaitracker.vcl";

sub vcl_recv {
    # After setting the client IP, before anything that may return.
    call matomoaitracker_recv;
}

sub vcl_backend_fetch {
    call matomoaitracker_backend_fetch;
}
```

`matomoaitracker_recv` also blocks `@@matomoaitracker` from the outside, and the view
itself refuses every request that came through Varnish (with an `X-Varnish` header): the
shipper calls Plone directly. Use the file of the same release as the add-on: its bot lists
match the add-on's.

With [plone-varnish](https://github.com/zestsoftware/plone-varnish) you need no copy:
since 1.2.0 its image has the file as `/etc/varnish/matomoaitracker.vcl`, unchanged, and
names the release it comes from in the label `io.github.collective.matomoaitracker.version`:

| collective.matomoaitracker | plone-varnish |
| --- | --- |
| 1.1.0 | 1.2.3 or later |
| 1.0.0 | 1.2.0 to 1.2.2 |

With an older plone-varnish, 1.1.0 still tracks the other AI bots, but not AI agents:
their requests are not logged as `agent`.

## Docker images 🐳

Each release publishes the varnishncsa and shipper images, so a project only adds two
services to its stack:

- `ghcr.io/collective/matomoaitracker-varnishncsa:<release>-varnish<X.Y>`: varnishncsa
  with [`ai-bots.format`](../../../varnishncsa/ai-bots.format). It waits for Varnish,
  and renames `ai-bots.log` to `ai-bots.log.1` once a day (`ROTATE_INTERVAL` in
  seconds, `0` for never), or earlier when it is larger than 100 MB (`ROTATE_SIZE` in
  bytes, `0` for no limit), so a flood of requests cannot fill the disk. It reads Varnish's shared memory log, so it needs the same
  Varnish version as varnishd, and its working directory. For another Varnish version,
  build it from the release:
  `docker build --build-arg VARNISH_VERSION=<X.Y> https://github.com/collective/collective.matomoaitracker.git#<release>:varnishncsa`.
  With other `QUERY`, `FORMAT_FILE` and `LOG_FILE` values, and a format file mounted in
  the container, it can also log other requests.
- `ghcr.io/collective/matomoaitracker-shipper:<release>`: the shipper, configured with
  environment variables (`matomo-ai-shipper --help`).

```yaml
services:
  varnish:
    image: varnish:9.1
    volumes:
      # Shared memory log, read by varnishncsa.
      - varnish-workdir:/var/lib/varnish/varnishd

  varnishncsa:
    image: ghcr.io/collective/matomoaitracker-varnishncsa:1.0.0-varnish9.1
    volumes:
      - varnish-workdir:/var/lib/varnish/varnishd
      - ai-bot-log:/var/log/varnish

  matomo-ai-shipper:
    image: ghcr.io/collective/matomoaitracker-shipper:1.0.0
    environment:
      # Directly to Plone, not through Varnish, which blocks @@matomoaitracker.
      MATOMO_AI_PLONE_URL: http://backend:8080/Plone
      MATOMO_AI_USERNAME: matomo-ai-shipper
      MATOMO_AI_PASSWORD: ${MATOMO_AI_SHIPPER_PASSWORD}
    volumes:
      - ai-bot-log:/var/log/varnish:ro
      - matomo-ai-shipper:/var/lib/matomo-ai-shipper

volumes:
  varnish-workdir: {}
  ai-bot-log: {}
  matomo-ai-shipper: {}
```

The three services share volumes, so in Docker Swarm they run on the same node. A second
varnishd cannot start while the old one uses the shared working directory: update the
`varnish` service with `order: stop-first`. The shipper keeps its position in its
volume and catches up after an outage of up to one rotation interval.

Shipper settings: `MATOMO_AI_PLONE_URL`, `MATOMO_AI_USERNAME`, `MATOMO_AI_PASSWORD` (or
`MATOMO_AI_PASSWORD_FILE`), `MATOMO_AI_LOG_FILE`, `MATOMO_AI_STATE_FILE`,
`MATOMO_AI_BATCH_SIZE`, `MATOMO_AI_FLUSH_INTERVAL`, `MATOMO_AI_MAX_BACKOFF`,
`MATOMO_AI_VERBOSE` (`true` in the image) and `MATOMO_AI_SCHEME`: the scheme of the
public URLs that are tracked, `https` by default. Varnish only sees `http` when TLS ends
in front of it, so the shipper does not take the scheme from the request.

The client IP in Matomo is the last address in `X-Forwarded-For` that is not private:
what comes before it was sent by the client and can be forged. When a proxy in front of
Varnish has a public address, like a CDN or a load balancer, its address is tracked
instead: list the addresses or networks of such proxies in `MATOMO_AI_TRUSTED_PROXIES`,
separated by commas.

A complete stack with [plone-varnish](https://github.com/zestsoftware/plone-varnish)'s
shared Plone rules, Traefik, Plone, varnishncsa, the shipper and a fake Matomo is in
[`examples/plone-varnish/`](../../../examples/plone-varnish/).

The images of releases after 1.1.0 are signed. Check that an image was built from the tag
of its release, by this repository, with the [GitHub CLI](https://cli.github.com/):

```shell
gh attestation verify oci://ghcr.io/collective/matomoaitracker-shipper:<release> \
  --repo collective/collective.matomoaitracker \
  --signer-workflow collective/collective.matomoaitracker/.github/workflows/docker.yml \
  --source-ref refs/tags/<release>
```

Keep `--source-ref`: without it, an image built from any branch passes as well.

## Without Docker 🖥️

For varnishncsa and the shipper as system services, see the systemd units and logrotate
configuration in [`varnishncsa/`](../../../varnishncsa/) and
[`shipper/`](../../../shipper/):

```shell
cp varnishncsa/ai-bots.format /etc/varnish/
cp varnishncsa/matomo-ai-varnishncsa.service shipper/matomo-ai-shipper.service /etc/systemd/system/
cp varnishncsa/matomo-ai.logrotate /etc/logrotate.d/matomo-ai
install -m 755 shipper/matomo_ai_shipper.py /usr/local/bin/matomo-ai-shipper
install -d -m 700 /etc/matomo-ai-shipper   # put the service user's password in ./password
systemctl enable --now matomo-ai-varnishncsa matomo-ai-shipper

# Run logrotate every hour, so it sees in time that the log is too large
install -d /etc/systemd/system/logrotate.timer.d
printf '[Timer]\nOnCalendar=\nOnCalendar=hourly\nAccuracySec=1m\n' > /etc/systemd/system/logrotate.timer.d/hourly.conf
systemctl daemon-reload && systemctl restart logrotate.timer
```

## Development 🛠️

Run formatting, linting, and tests with:

```shell
make check
```

Run tests only with:

```shell
make test
```

## License 📄

This project is licensed under MIT.

## Credits 🙏

Generated using [Cookieplone](https://github.com/plone/cookieplone/).
