<div align="center">
    <h1 align="center">collective.matomoaitracker</h1>
</div>
<p align="center">
  <a href="https://pypi.org/project/collective.matomoaitracker/"><img src="https://img.shields.io/pypi/v/collective.matomoaitracker" alt="PyPI"></a>
  <a href="https://pypi.org/project/collective.matomoaitracker/"><img src="https://img.shields.io/pypi/pyversions/collective.matomoaitracker" alt="PyPI - Python Version"></a>
  <a href="https://pypi.org/project/collective.matomoaitracker/"><img src="https://img.shields.io/pypi/frameworkversions/plone/collective.matomoaitracker" alt="PyPI - Plone Versions"></a>
  <a href="https://pypi.org/project/collective.matomoaitracker/"><img src="https://img.shields.io/pypi/wheel/collective.matomoaitracker" alt="PyPI - Wheel"></a>
  <a href="https://pypi.org/project/collective.matomoaitracker/"><img src="https://img.shields.io/pypi/l/collective.matomoaitracker" alt="PyPI - License"></a>
  <a href="https://pypi.org/project/collective.matomoaitracker/"><img src="https://img.shields.io/pypi/status/collective.matomoaitracker" alt="PyPI - Status"></a>
  <a href="https://github.com/collective/collective.matomoaitracker/actions/workflows/main.yml"><img src="https://github.com/collective/collective.matomoaitracker/actions/workflows/main.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/astral-sh/ruff"><img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json" alt="Ruff"></a>
  <a href="https://github.com/collective/collective.matomoaitracker/graphs/contributors"><img src="https://img.shields.io/github/contributors/collective/collective.matomoaitracker" alt="GitHub contributors"></a>
  <a href="https://github.com/collective/collective.matomoaitracker"><img src="https://img.shields.io/github/stars/collective/collective.matomoaitracker?style=social" alt="GitHub Repo stars"></a>
</p>

An add-on for Plone that shows in Matomo which AI bots visit your site, and which pages they read.

Most AI bots do not run JavaScript, so the normal tracking code of Matomo does not see them. This
add-on takes their requests from the log of Varnish, the cache in front of Plone.

## Key features ✨

- Shows the pages that AI assistants, like ChatGPT and Claude, fetch for their users in
  Matomo's **AI Chatbots** report.
- Optionally shows all AI bots, also the crawlers that collect pages for AI search engines and
  for training AI models, in a separate Matomo site. The statistics about people stay clean.
- Recognises AI agents that use a real browser, like ChatGPT's agent, for Matomo's AI agent
  reports in that separate site.
- Also counts the requests that Varnish answers from its cache, which Plone never sees.
- Does not slow down your site: the tracking happens afterwards, from the log.
- Loses nothing when Plone or Matomo is down for a few hours: the tracking catches up later.
- Tracks pages and documents, like PDFs (as downloads), and skips images, styles and scripts.

Works with Plone 6 and Matomo 5.8 or later, tested with Matomo 5.14 and 6.0.

## Quickstart 🚀

The bare minimum: see in your own Matomo which pages AI assistants like ChatGPT and
Claude fetch for their users. You need:

- a Plone 6 site that runs with Docker Compose, with **Varnish** (the cache) in front of it,
- **Matomo** 5.8 or later, in which your website is already a site (Matomo calls every
  website it measures a *site*),
- `docker compose` version 2.

You add two small containers to your stack. **varnishncsa** writes the requests of AI bots
from Varnish's log to a file, and the **shipper** sends that file to Plone every few
seconds. The add-on in Plone passes them on to Matomo:

```text
AI bot ──> Varnish ──> Plone
              │
              └─ log ──> varnishncsa ──> shipper ──> Plone (this add-on) ──> Matomo
```

The names `varnish` and `backend` below are the service names of a project made with
[Cookieplone](https://github.com/plone/cookieplone), and `Plone` is the ID of the Plone
site. Change them when yours are different.

### 1. Install the add-on in Plone

Add `collective.matomoaitracker` to the dependencies of your project, in a Cookieplone
project that is `dependencies` in `backend/pyproject.toml`:

```toml
dependencies = [
    # ... what you already have
    "collective.matomoaitracker==1.1.0",
]
```

Rebuild and restart the backend, and activate **collective.matomoaitracker** in Plone
under *Site Setup* > *Add-ons*.

### 2. Let Varnish recognise AI bots

Varnish has to know which visitors are AI bots. The add-on has a configuration file for that.
Download it next to your own `.vcl` file (Varnish's configuration):

```shell
curl -O https://raw.githubusercontent.com/collective/collective.matomoaitracker/1.1.0/varnish/matomoaitracker.vcl
```

Copy it into the Varnish image, in the `Dockerfile` of Varnish. In a Cookieplone project
both files are in `devops/varnish/etc/`, so the line is:

```dockerfile
COPY etc/matomoaitracker.vcl /etc/varnish/matomoaitracker.vcl
```

Then use it in your own `.vcl` file. Keep the `vcl 4.1;` line at the top, and leave out
`import std;` when it is already there:

```vcl
import std;
include "matomoaitracker.vcl";

sub vcl_recv {
    call matomoaitracker_recv;
    # ... the rest of your vcl_recv
}

sub vcl_backend_fetch {
    call matomoaitracker_backend_fetch;
}
```

Do you use the image of [plone-varnish](https://github.com/zestsoftware/plone-varnish), 1.2.3
or later? It already has the file: skip the download and the `COPY` line.

### 3. Add the two containers to `docker-compose.yml`

Merge this with your own `docker-compose.yml`. `varnish` is the service you already have: it
only gets the extra volume. The other two services are new.

```yaml
services:
  varnish:
    volumes:
      # Lets varnishncsa read Varnish's log.
      - varnish-workdir:/var/lib/varnish/varnishd

  varnishncsa:
    # varnish9.1 is the version of Varnish: it must be the version you run.
    image: ghcr.io/collective/matomoaitracker-varnishncsa:1.1.0-varnish9.1
    volumes:
      - varnish-workdir:/var/lib/varnish/varnishd
      - ai-bot-log:/var/log/varnish
    depends_on:
      - varnish

  matomo-ai-shipper:
    image: ghcr.io/collective/matomoaitracker-shipper:1.1.0
    environment:
      # Directly to Plone, not the public URL: Varnish blocks the add-on's address.
      MATOMO_AI_PLONE_URL: http://backend:8080/Plone
      # The Plone user you create in step 4.
      MATOMO_AI_USERNAME: matomo-ai-shipper
      MATOMO_AI_PASSWORD: ${MATOMO_AI_SHIPPER_PASSWORD}
    volumes:
      - ai-bot-log:/var/log/varnish:ro
      - matomo-ai-shipper:/var/lib/matomo-ai-shipper
    depends_on:
      - varnishncsa
      - backend

volumes:
  varnish-workdir: {}
  ai-bot-log: {}
  matomo-ai-shipper: {}
```

Put a password of your choice in the `.env` file next to `docker-compose.yml`:

```shell
MATOMO_AI_SHIPPER_PASSWORD=choose-a-long-password
```

With another version of Varnish, varnishncsa cannot read its log and nothing is tracked.
Projects made with Cookieplone run Varnish 8.0 by default, for which there is no ready-made
image. Docker then builds it for you, when you replace the `image:` line of `varnishncsa` by:

```yaml
    build:
      context: https://github.com/collective/collective.matomoaitracker.git#1.1.0:varnishncsa
      args:
        VARNISH_VERSION: "8.0"
```

Start the stack:

```shell
docker compose up -d --build
```

Do you deploy with Docker Swarm? Two Varnish containers cannot use the same log volume, so a
new Varnish does not start while the old one still runs. Set `order: stop-first` in the
`update_config` of `varnish`, and run `varnish`, `varnishncsa` and `matomo-ai-shipper` on
the same node.

### 4. Create the Plone user of the shipper

The shipper logs in to Plone to deliver its data. In Plone, under *Site Setup* > *Users*, add
the user `matomo-ai-shipper` with the password from your `.env` file. Then tick the role
**Matomo AI Tracker** for it in the list of users, and save. All this role adds is the
permission to deliver AI bot requests.

### 5. Connect Plone to Matomo

In Matomo, look up two things:

- the **site ID** of your website: the number in the *ID* column under *Administration* >
  *Websites* > *Manage*. It is the same number as `setSiteId` in the tracking code of your
  website.
- a **token**, a password for programs: create one under *Personal* > *Security* >
  *Auth tokens*, as a user with *Write* access to the site. Matomo 6 asks for the access of
  the token as well: choose *Write*. Copy the token right away, Matomo shows it only once.

In Plone, fill them in under *Site Setup* > *Matomo AI Chatbot Tracking*. With Volto this page
is only in Classic UI: in a Cookieplone project at
`https://www.example.com/ClassicUI/@@matomo-ai-controlpanel`.

| Field | Value |
| --- | --- |
| Matomo Site ID | the site ID of your website, for example `1` |
| Matomo Base URL | the address of Matomo, for example `https://matomo.example.com` |
| Matomo token | the token |

Leave the other fields as they are, choose **Save**, and then **Test connection**. It shows
the name of your website in Matomo when everything is right.

So the site ID does not go in your `docker-compose.yml`: the shipper only knows Plone, and Plone
knows Matomo. The `MATOMO_SITE_ID` in the `docker-compose.yml` of this repository is only read
by its own development stack.

### 6. Check that it works

Visit your site as if you are Claude, with your own URL:

```shell
curl -A "Claude-User/1.0" https://www.example.com/
```

In the control panel, *Tracking status* counts the request a few seconds later. In Matomo it
is under *AI Assistants* > *AI Chatbots Overview*, once Matomo has updated its reports. On a
test site without any visitors that report stays empty: Matomo only builds it for days that
also have a normal visit.

You now see the AI assistants. Most AI bots are still hidden, the next chapter shows them.

## See the hidden bots: a second Matomo site 🔍

A server can be busy all night while Matomo shows hardly any visitors. Often these are
crawlers: bots like GPTBot, ClaudeBot and Bytespider, which read whole websites to train AI
models or to fill the index of an AI search engine. You do not see them in Matomo:

- they do not run JavaScript, so the tracking code in your pages never notices them,
- Matomo's AI Chatbots report only shows AI assistants that fetch a page for a user, and
  leaves crawlers out.

The add-on does see them, because it reads Varnish's log. But to show them in full, Matomo has
to store their requests as *visits*, the same way it stores people. In the Matomo site of your
website that would spoil your statistics: thousands of visits nobody made, and a list of most
visited pages chosen by bots. So give the bots a Matomo site of their own. It is not another
website, only a separate place in Matomo to count them:

| | Your regular Matomo site | The second site, "AI bots" |
| --- | --- | --- |
| Visits | as before, the add-on adds none | every request of an AI bot counts here |
| AI assistants (Claude-User, ChatGPT-User) | in the AI Chatbots report, not as visits | yes |
| AI crawlers (GPTBot, ClaudeBot, OAI-SearchBot) | no | yes |
| Answers | What do people read? Which pages do AI assistants use in their answers? | Which bots come, when, for which pages, and how much work do they give Plone? |

The second site is optional, and nothing changes in `docker-compose.yml`: you only need Matomo
and the control panel in Plone.

### 1. Create the site in Matomo

Under *Administration* > *Websites* > *Manage*, add a new website with the name `AI bots` and
the URL of your website. Note its ID, for example `2`. Give the Matomo user of your token
*Write* access to this site too.

### 2. Create three custom dimensions

A *custom dimension* is an extra column in Matomo's reports. Without them you see that bots
came, but not which ones. Create them under *Administration* > *Websites* > *Custom
Dimensions*, for the site `AI bots`, as **Action** dimensions, and note their IDs:

| Name | What you see in it |
| --- | --- |
| AI bot category | `user` (AI assistant), `search`, `training` or `agent` (AI that uses a real browser) |
| Cache status | `hit`: Varnish answered from its cache. `miss` or `pass`: Plone had to do the work |
| Bot name | for example `GPTBot` or `ClaudeBot` |

### 3. Fill in the IDs in Plone

In the control panel *Matomo AI Chatbot Tracking*, next to the settings you already have:

| Field | Value |
| --- | --- |
| Matomo Site ID | stays the ID of your website, for example `1` |
| Matomo AI bots Site ID | the ID of the new site, for example `2` |
| Bot category dimension ID | the ID of *AI bot category* |
| Cache status dimension ID | the ID of *Cache status* |
| Bot name dimension ID | the ID of *Bot name* |

Save, and choose **Test connection** again: it now lists both sites and the three dimensions.

### 4. Matomo 6: let bots from the cloud through

Most crawlers run in the cloud, and Matomo 6 ignores visits from there by default. The second
site then stays almost empty, without an error. Which two settings to switch off is in
[Matomo's tracking spam prevention](https://github.com/collective/collective.matomoaitracker/blob/main/src/collective/matomoaitracker/README.md#matomos-tracking-spam-prevention). They apply to all
sites in your Matomo.

### 5. Check that it works

Visit your site as if you are a crawler:

```shell
curl -A "GPTBot/1.2" https://www.example.com/
```

In Matomo, choose the site `AI bots`. The request is there as a visit, and under *Behaviour* you
find a report for each of the three dimensions. The visits of your regular site did not change.

## More documentation 📚

[The add-on's README](https://github.com/collective/collective.matomoaitracker/blob/main/src/collective/matomoaitracker/README.md) has the details: how it works, all settings, keeping the token out of
the database, checking the signatures of the images, and running without Docker. A complete
example with plone-varnish and Traefik is in
[`examples/plone-varnish`](https://github.com/collective/collective.matomoaitracker/tree/main/examples/plone-varnish).

## Contribute

- [Issue tracker](https://github.com/collective/collective.matomoaitracker/issues)
- [Source code](https://github.com/collective/collective.matomoaitracker/)

### Prerequisites ✅

-   An [operating system](https://6.docs.plone.org/install/create-project-cookieplone.html#prerequisites-for-installation) that runs all the requirements mentioned.
-   [uv](https://6.docs.plone.org/install/create-project-cookieplone.html#uv)
-   [Make](https://6.docs.plone.org/install/create-project-cookieplone.html#make)
-   [Git](https://6.docs.plone.org/install/create-project-cookieplone.html#git)
-   [Docker](https://docs.docker.com/get-started/get-docker/) (optional)

### Development Installation 🔧

1.  Clone this repository, then change your working directory.

    ```shell
    git clone git@github.com:collective/collective.matomoaitracker.git
    cd collective.matomoaitracker
    ```

2.  Install this code base. This also builds the Docker images for the full stack.

    ```shell
    make install
    ```

### Docker stack 🐳

The full stack runs in Docker:

```text
requests:  Varnish (8001) -> Nginx VirtualHostMonster (8002) -> Plone site "Plone" (8003)
tracking:  Varnish log -> varnishncsa -> ai-bots.log -> shipper -> Plone -> Matomo (8004)
```

Varnish's configuration (`varnish/default.vcl`) is based on the one of Plone's
cookieplone project templates, tuned for plone.app.caching: Plone purges changed
content from Varnish, logged-in users are not cached. For the tracking, Varnish only
classifies AI bots and writes the result to its log, it makes no HTTP calls. varnishncsa writes the AI bot requests to a log file, which the shipper sends
in batches to Plone, and Plone forwards them to Matomo. By default that is a fake
Matomo, which records what it receives for the tests.

```shell
make stack-start
```

On start the Plone site is created, the Matomo settings are applied and the service
user for the shipper is created. Settings can be overridden with environment
variables or in a `.env` file, see `.env.example`:

```shell
cp .env.example .env
```

Note: if you change anything to the `create_site.py` script, you must remove the
`matomoaitracker-plone` image, otherwise this has no effect.

Simulate an AI chatbot visit, and see what reached the fake Matomo a few seconds
later:

```shell
curl -A "Claude-User/1.0" http://localhost:8001/
curl http://localhost:8004/_requests
```

Test the VCL and the varnishncsa format with `varnishtest`:

```shell
make varnish-test
```

Test the whole tracking chain against the running stack with the fake Matomo:
every AI bot is tracked once in the right category, also from the cache, other
requests are not, bots are not slowed down, and outages of Matomo or the shipper
delay tracking without losing it. These are the pytest tests in `tests/stack`, which
`make test` skips because they need the stack:

```shell
make stack-test
```

The tests run with Plone's caching policy, and again with pages cached in Varnish for
60 seconds (`moderateCaching`), restoring the policy afterwards. They log in to Plone's
REST API as `admin:admin` for that, set `PLONE_ADMIN=user:password` for other
credentials.

#### With a real Matomo

The fake Matomo shows what Plone sends, a real Matomo shows what it stores. With
`MATOMO_VERSION` the stack runs the official Matomo image of that version with
MariaDB instead of the fake Matomo (`docker-compose.matomo.yml`):

```shell
make stack-start stack-test MATOMO_VERSION=6.0
```

`make stack-start` then installs Matomo with its web installer, creates the AI bots
site with its custom dimensions and a Matomo user `plone` with Write access, and saves
that user's token in Plone (`scripts/setup_matomo.py`). Like a new installation, Matomo
6 blocks visits from cloud networks: the setup loads the cloud IP ranges as Matomo's
daily task does. Log in to Matomo on http://localhost:8004 as `admin` with the password
`matomo-admin`.

The tests check the AI Chatbots requests in Matomo's database and the visits of the AI
bots site through its Live API. `tests/stack/test_matomo.py` also shows how Matomo's
settings and tokens affect the tracking: visits from cloud networks, and tokens without
Write access.

Pass the same `MATOMO_VERSION` to every `make stack-*` target. The official image does
not update the Matomo files in its volume: before using another version, remove the
data with `make stack-remove-data`, with the `MATOMO_VERSION` the stack runs.

Other targets: `make stack-logs`, `make stack-stop` and `make stack-remove-data`.


### Release 📦

`make release`.  A release that changes `varnish/matomoaitracker.vcl` also needs a
release of [plone-varnish](https://github.com/zestsoftware/plone-varnish), which ships
that file: `make update-matomoaitracker VERSION=<release>` there.

### Cookieplone 🍪

This package was generated with [Cookieplone](https://plone.github.io/cookieplone/), from its
`backend_addon` template. The answers given then are in `.cookieplone.json`. To see what changed
in the template since, generate a fresh copy with the same answers in an empty folder, and
compare it with this package:

```shell
uvx cookieplone --no-input --answers-file .cookieplone.json --output-dir ../fresh-copy
diff -ru --exclude=.git --exclude=.venv --exclude=instance ../fresh-copy/collective.matomoaitracker .
```

Take over by hand what is useful. Do not generate over this package with `-f`: that replaces
the README, the Makefile and code by those of an empty add-on.

New features, like a behavior or a control panel, are written by hand, see the
[Plone backend documentation](https://6.docs.plone.org/backend/index.html).

## License

The project is licensed under MIT, see [LICENSE.md](LICENSE.md).

## Credits and acknowledgements 🙏

Generated using [Cookieplone (2.0.0)](https://github.com/plone/cookieplone) and [cookieplone-templates (fa8eca4)](https://github.com/plone/cookieplone-templates/commit/fa8eca4f3ea456538542b6b07f9bceaa05127fd2) on 2026-09-30 17:16:12.816436. A special thanks to all contributors and supporters!
