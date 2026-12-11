# Optional backend integrations

Consult only the paragraph for a selected integration. Generate each enabled product document with its purpose, trust boundary, setup prompts, bounded failures, acceptance probes and operational recovery.

## External inference

In `docs/INFERENCE.md` specify the provider's supported HTTPS contract, approved task/model, endpoint configuration, authentication mechanism, input data policy, timeout, quota and response validation. Use a backend aiohttp session; keep model choice configurable and keys service-specific. Handle malformed/partial output, quota exhaustion, provider outage and ambiguous billed requests. Validate with deterministic fixtures and an explicitly bounded real-host probe. Never send production user data in smoke tests.

## Telegram HTTP bot

In `docs/TELEGRAM-BOT.md` record the selected update-delivery method and allowed chats/users/actions. Use the aiohttp HTTP Bot API with a token-only identity. A webhook requires a reachable protected listener; polling needs outbound HTTP only. Check sender authorization, deduplicate update IDs and persist progress after durable handling. Respect retry-after and bound sends. Scrub token-bearing URLs from logs, exception messages and diagnostic traces. Use a designated test chat for operator-approved end-to-end checks.

## Telegram application identity

In `docs/TELEGRAM-USER.md` document the approved Telethon version (minimum in STACK.md), application ID/hash and the operator-authorized interactive login sequence, including one-time code and second factor if requested. Provision a session once, store it as a protected credential, and enforce a single active client per session. Make repeat install and service restart reuse that session. Bound reconnect and flood waits, distinguish revoked authorization from transient transport failure, and surface an operator action to reauthorize. Never launch an interactive prompt from systemd.

## Protected diagnostics

In `docs/DIAGNOSTICS.md` specify who can enable capture, destination, maximum size, expiry, access control, rotation and deletion. Keep journald sanitized at all times. Use restrictive permissions before writing a capture, redact credentials and sensitive payload fields before persistence and restrict export. Capture starts disabled, expires automatically and stays separate from normal logs. Exercise access denial, rotation, expiry and redaction with synthetic values.
