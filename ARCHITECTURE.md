# Lawra Bot for Python

## Scope and decisions

Target the Lawra v1 developer-hosted direct chat API. A bot runs on the developer's machine, worker, or HTTPS service. This repository owns the client, tests, examples, and documentation. The Lawra web project owns authentication, user consent, moderation, database records, storage, quotas, and the API. No database or Cloudflare credentials belong in the SDK.

Use Python 3.10+, asyncio and a pooled HTTPX client. Both polling and signed webhook delivery feed one dispatcher. Keep hosting frameworks optional. Expose async method calls for custom event loops and a synchronous run() entry point for scripts. Keep per-bot state on the instance. No global registration, telemetry or transcript storage.

```mermaid
flowchart LR
  P[Poll worker] -->|getUpdates| A[Lawra v1]
  A --> P
  P --> M[Message]
  A -->|signed POST| V[Verify raw body and time]
  V -->|challenge| H[Proof header]
  V --> M
  M --> D[Callback / command / fallback]
  D --> U[Developer handler]
  U -->|reply or ack| C[Bot client]
  C -->|Bearer over HTTPS| A
  C -->|unsigned client, signed URL| R[Private R2]
```

## Contracts and failure handling

- Profile and delivery use getMe and getUpdates. Poll a single worker per token every 5 seconds or slower. Drain updates sequentially for stable ordering. Back off to 60 seconds when idle or temporarily unavailable. Stop on invalid credentials or a connected webhook. Treat a rate limit as a pause. Do not retry a new upload reservation on ambiguous failures.
- A turn is scoped to (bot, chatId, updateId). Acknowledge ignored events. A handler explicitly replies or acknowledges. Never acknowledge a handler that raises. Reuse identical reply payloads and file IDs after lost confirmations. Use editMessageText or deleteMessage on an existing reply. Respond with a single message or one atomic text batch. The separate notification API requires admin approval and a subscription per topic. No room access.
- Resolve callbacks before slash commands, then ordinary messages. Command registration in Python routes text locally. The developer controls the visible menu in LawraDev. Validate button counts, UTF-8 data and UTF-16 text before sending.
- Files use prepareUpload, a conditional PUT, then one of sendPhoto, sendVideo, sendVoice, sendAudio, sendDocument and sendMediaGroup. getFile returns temporary access. Keep bearer tokens off storage requests, reject redirects, bound downloads, and never trust incoming file names as paths.
- Webhook verification covers timestamp, delivery ID and original bytes. Compare signatures in constant time, answer verification challenges and reject stale or mismatched events. Return success only after handling. Delivery can repeat in both modes. Store application-side idempotency keys for external actions in durable storage keyed by bot and update ID. A signature alone cannot guarantee exactly-once execution.
- Keep tokens in server environment variables. Disable HTTP request logging for signed URLs. Never bundle credentials, use the developer recovery key as a token, or automatically fall back to another origin.

## Delivery plan and acceptance gates

| Phase | Deliverable | Gate |
| --- | --- | --- |
| 0 | Independent Git repository, v1 contract and scope | No changes to the website or dependencies on its checkout |
| 1 | Client, types, errors, async lifecycle | Validate auth, payloads, timeouts and malformed responses |
| 2 | Decorators, polling, buttons, edits and deletion | Test command arguments, callback priority, redelivery and backoff |
| 3 | Upload, download and media replies | Exercise all six media sends and credential separation |
| 4 | Signed webhook adapter | Verify challenge proof, valid events, tampering, expiry and retry status |
| 5 | Examples, package and CI | Run tests, build wheel and sdist, install wheel in isolation and test against a private local bot |
| 6 | Private beta | Test a developer-hosted bot, actual R2 and HTTPS webhook delivery with fresh credentials. Check stopped chats and rate limits. Review API ergonomics with developers |
| 7 | Publication | Confirm license, repository owner and PyPI name. Build and check the distributions, then publish directly to PyPI using Trusted Publishing. Verify installation and keep a changelog |

The 1.x public contract covers documented SDK methods and types for Bot API v1. Preserve call signatures from 0.1.0 and Python 3.10 support. Use a major release and migration notes for incompatible changes. Private attributes, example programs, hosting settings and server quotas are outside this contract.

Polling remains sequential. Stateful bot instances serialize each chat through a bounded pool of locks. Coordinate multiple processes externally. The client does not provide durable exactly-once processing. The platform keeps admin approval and user consent separate for Mini Apps and notifications.
