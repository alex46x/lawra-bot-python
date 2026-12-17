# Releasing lawra-bot

## 1.0.0

This release rolls the messaging, framework and consent changes below into one upgrade from 0.1.0. It adds pagination, composable predicates and per-process serialization for stateful handlers. The 0.2–0.4 entries describe implementation milestones bundled in 1.0.0.

## 0.4.0

Add opt-in scheduled inbox notifications and Mini App launch verification.

## 0.3.0

Add routing, middleware, message filters and expiring conversation state.

## 0.2.0

Add atomic text batches, quoted replies, optional Markdown, activity indicators, URL and copy buttons and keyboard edits. Existing handlers and plain-text replies retain their wire format.

## 0.1.0

First public release of the async Python SDK for Lawra Bot API v1.

- Handle commands, text, attachments and button callbacks in direct chats.
- Poll for updates, reply once per update, acknowledge, edit or delete a reply.
- Upload and download media, send albums and attach audio thumbnails.
- Verify signed webhook requests on approved HTTPS hosts. Webhook delivery remains a pilot. Use polling if your host has not been approved.

## Maintainer checklist

1. Update the version in `pyproject.toml` and the release notes. Check the SDK repository for credentials and review the Python SDK checks on `main`.
2. Configure [PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/) for `lawra-bot`, owner `alex46x`, repository `lawra-bot-python`, workflow `publish.yml`. Leave the environment blank to match this workflow. Limit workflow write access to trusted maintainers. No PyPI API token is needed.
3. Go to [Publish to PyPI](https://github.com/alex46x/lawra-bot-python/actions/workflows/publish.yml), select **Run workflow** on `main` and enter the exact version. Leave **Publish to production PyPI** unchecked to build downloadable distributions only. Each run builds from its selected commit.
4. For a production release, verify the commit and version, check **Publish to production PyPI** and run the workflow. Only the publishing job receives OIDC permission. Pushes and pull requests never publish.
5. Check the [PyPI files](https://pypi.org/project/lawra-bot/#files) and install the exact version in a clean environment. Tag the published commit with `v` followed by the version. Never reuse a published filename.
