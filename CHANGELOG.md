# Changelog

<!--
   You should *NOT* be adding new change log entries to this file.
   You should create a file in the news directory instead.
   For helpful instructions, please see:
   https://github.com/plone/plone.releaser/blob/master/ADD-A-NEWS-ITEM.rst
-->

<!-- towncrier release notes start -->

## 1.2.0 (2026-12-21)


### Feature

- The published images of the latest release are rebuilt under the same tags when their Python or Varnish base image is updated. [#15](https://github.com/collective/collective.matomoaitracker/issues/15)
- The published images are signed, so sites can check that they were built from the tag of the release, see the README. 


### Bugfix

- The client IP in Matomo can no longer be forged with an `X-Forwarded-For` header: the shipper tracks the last address that is not private. List proxies with a public address in the new setting `MATOMO_AI_TRUSTED_PROXIES`. 
- The varnishncsa image also rotates its log when it is larger than 100 MB (`ROTATE_SIZE`), so a flood of requests cannot fill the disk. For logrotate, run it every hour, see the README. 
- `@@matomoaitracker` refuses requests that came through Varnish, with any spelling of its URL, and requests that are not `application/json`. 


### Internal

- Update docker/login-action, used to publish the images, to 4.8.0. [#14](https://github.com/collective/collective.matomoaitracker/issues/14)
- Drop the unused dependencies `z3c.jbot` and `plone.classicui`, and develop and test with Plone 6.2.4. [#16](https://github.com/collective/collective.matomoaitracker/issues/16)
- Renovate instead of Dependabot: updates of the Docker images, the Plone version and the GitHub Actions. [#18](https://github.com/collective/collective.matomoaitracker/issues/18)
- GitHub Actions pinned to commits, and with a read-only token except for publishing the images. 
- PyPI classifier Development Status is now Production/Stable. 
- Remove `make add` and `bobtemplate.cfg`: they are for plonecli, this package is made with Cookieplone. 


### Documentation

- README badges in one centred row on GitHub and PyPI; Ruff badge instead of Black. 
- README of the add-on: the images of 1.1.0 in the Compose example, and the right repository name in the links. 
- README: a quickstart with the bare minimum, why and how to use a second Matomo site for all AI bots, and Cookieplone instead of plonecli. 

## 1.1.0 (2026-12-04)


### Feature

- Test connection checks that the token can track the time and client IP of the requests, and whether Matomo's tracking spam prevention blocks AI crawlers: Matomo 6 blocks cloud networks by default. It shows the Matomo version, and warnings next to errors. [#8](https://github.com/collective/collective.matomoaitracker/issues/8)
- Track AI agents that browse with a real browser, like ChatGPT's agent, in the AI bots site as the new category `agent`: Varnish knows them by their Web Bot Auth `Signature-Agent` header or their User-Agent (Amazon Nova Act), and Plone passes the Web Bot Auth headers on for Matomo's AI agent reports. The changed `varnish/matomoaitracker.vcl` and `varnishncsa/ai-bots.format` need to be deployed with the shipper; sites tracking all categories in the AI bots site get the new one with the upgrade step. [#9](https://github.com/collective/collective.matomoaitracker/issues/9)


### Bugfix

- Test connection shows Matomo's error message also when Matomo answers it with HTTP 401, as Matomo 5 and 6 do. The tracking status reports HTTP 401 and 403 from Matomo as a refused token, and the log no longer shows `None` for the rejected requests of Matomo 6. [#8](https://github.com/collective/collective.matomoaitracker/issues/8)


### Documentation

- Matomo 6: create the token with Write or Inherit access, and switch off the cloud blocking of tracking spam prevention for the AI bots site. Tested with Matomo 5.14 and 6.0. [#8](https://github.com/collective/collective.matomoaitracker/issues/8)

## 1.1.0a1 (2026-12-04)


### Tests

- The stack tests also run against a real Matomo: `make stack-start stack-test MATOMO_VERSION=<X.Y>`. CI runs them with Matomo 5.14 and 6.0. [#7](https://github.com/collective/collective.matomoaitracker/issues/7)

## 1.0.0 (2026-12-03)


### Feature

- The add-on is licensed under MIT instead of GPL-2.0-only. [#5](https://github.com/collective/collective.matomoaitracker/issues/5)


### Documentation

- plone-varnish 1.2.0 and later ships `matomoaitracker.vcl`: sites with plone-varnish include it without a copy of their own. [#5](https://github.com/collective/collective.matomoaitracker/issues/5)

## 1.0.0a2 (2026-12-03)


### Breaking

- `varnish/matomoaitracker.vcl` defines the subroutines `matomoaitracker_recv` and `matomoaitracker_backend_fetch`, call them from your `vcl_recv` and `vcl_backend_fetch`.
  The shipper tracks every URL as `https`, unless `--scheme` (`MATOMO_AI_SCHEME`) is `http`, instead of taking the scheme from `X-Forwarded-Proto`: Varnish only sees `http` when TLS ends in front of it. `--default-scheme` is the old name of `--scheme`, and `ai-bots.format` no longer has the `proto` field. [#3](https://github.com/collective/collective.matomoaitracker/issues/3)


### Feature

- Publish the Docker images `ghcr.io/collective/matomoaitracker-shipper` and `ghcr.io/collective/matomoaitracker-varnishncsa` with each release. The varnishncsa image waits for Varnish and rotates its log once a day. The shipper takes all its options as environment variables. [#3](https://github.com/collective/collective.matomoaitracker/issues/3)


### Bugfix

- The control panel refuses the Matomo Site ID as AI bots Site ID, and **Test connection** reports it: crawler visits would mix with the visits of people. The development stack uses site 2 for the AI bots. [#3](https://github.com/collective/collective.matomoaitracker/issues/3)


### Internal

- Develop and test with Plone 6.2.3. [#3](https://github.com/collective/collective.matomoaitracker/issues/3)

## 1.0.0a1 (2026-10-08)


### Breaking

- Track AI bots from the Varnish log instead of with a synchronous libvmod-curl call, so bots are no longer slowed down and cache hits are tracked without any HTTP call. Varnish classifies bots as user, search or training and logs that, varnishncsa writes the requests to a file, and a new shipper (`shipper/matomo_ai_shipper.py`) sends them in batches to `@@matomoaitracker`, which forwards them to Matomo's bulk tracking API with the original request time. AI assistants go to Matomo's AI Chatbots report; optionally all AI bots go to a separate Matomo site with the bot category and cache status as custom dimensions. Outages of Plone or Matomo delay tracking instead of losing it.

  `@@matomoaitracker` now only accepts POSTed JSON batches from users with the new `collective.matomoaitracker: Submit tracking events` permission (role "Matomo AI Tracker"), and needs the Matomo token in the `MATOMO_AI_TOKEN_AUTH` environment variable. `varnish/varnish.vcl` is replaced by `varnish/matomoaitracker.vcl`, which is included at the top level of the VCL. 


### Feature

- Add a Docker stack for development: Varnish in front of Nginx doing the VirtualHostMonster rewrites to Plone, with varnishncsa, the shipper and a fake Matomo for the tracking. `make install` builds the images, `make stack-start` runs them, `make varnish-test` and `make stack-test` test them. Settings can be put in a `.env` file, see `.env.example`. Varnish uses the configuration of Plone's cookieplone templates. 
- Add an optional "Bot name" custom dimension to the AI bots site, with the name of the bot like GPTBot or ClaudeBot, to see which crawlers cause load peaks. 
- Add the Gemini-Deep-Research and Google-NotebookLM AI assistants, skip the resources of pages (configurable as "Excluded URLs" in the control panel), track documents like PDFs as downloads based on their content type, and send `source=Varnish` with requests for the AI Chatbots report. 
- Give site administrators more control in the control panel: switch AI bot tracking off, choose which bot categories are tracked in the AI bots site, check the settings against Matomo with "Test connection", and see when the shipper last delivered, how many requests were tracked, and the last error. 
- The Matomo token can be pasted in the control panel. It is never sent back to the browser, saving the form with an empty token field keeps it, and "Remove token" removes it. The `MATOMO_AI_TOKEN_AUTH` environment variable still works and overrides the stored token. 
- The `MATOMO_AI_TRACKING_ENABLED` environment variable overrides the "Track AI bots" setting, which the control panel then shows read-only. Use it to track only in production, also when its database is copied to other environments.
