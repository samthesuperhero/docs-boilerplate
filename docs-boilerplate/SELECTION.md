# Interview and instantiate

Use [boilerplate.toml](boilerplate.toml) as the authority. Ask the baseline questions first. Explain one capability group at a time. An explicit “none of these” may set all named toggles in that group to false. Record the human's answer and rationale in the decision log. Offer the smallest deployment serving the first operation.

| Ask about | Tradeoff and follow-up |
| --- | --- |
| Process layout | Default to one asyncio process in one unit. Discuss concurrent jobs or bounded worker tasks if the operation needs them. Keep one backend deployment and virtualenv. |
| HTTP and WebSockets | Choose inbound API, outbound client, and live push separately. A local worker needs none by default. WebSockets require an inbound listener and add reconnect and shutdown behavior. See [network interfaces](NETWORK.md). |
| Persistent relational state | Select PostgreSQL for durable queries and transactions. Confirm ownership, recovery and migration needs. See [database](DATABASE.md). |
| Browser frontend | Select plain static assets or a generated static bundle, and public or backend-session access. A public static site can run alongside a backend with no listener. Session access requires the listener. See [frontend](FRONTEND.md). |
| Messaging | Choose only for communication crossing a process/service boundary. Ask per participating service whether to use durable commands/events (recommended) or true bounded RPC. See [RabbitMQ](RABBITMQ.md). |
| External integrations | Ask separately about inference, token-only bots, and full Telegram user identities. The first two require outbound HTTP. See [integrations](INTEGRATIONS.md). |
| Deep diagnostics | Normal journald reporting is always present. Ask whether protected detailed captures are needed and agree access and retention if selected. See [integrations](INTEGRATIONS.md). |

## Selection file

Write `docs/selected.toml` with exactly two tables. Under `[values]` use the registry field names and declared TOML types. A slug is a lowercase letter followed by lowercase ASCII letters, digits or internal hyphens. Use a nonempty list of named RHEL-family releases for `target_releases`. Under `[features]` provide one explicit TOML boolean per feature. Required dependencies must also have informed consent. Omit conditional values when their feature is inactive. The provenance value comes from the reviewed commit, never from a guessed revision.

When messaging is selected, `values.broker_modes` is a nonempty inline table mapping each participating service slug to one of the registered messaging modes. Include the product backend service ID. Keep deployment endpoints, credentials, tokens and host-specific config out of selection files.

## From selections to documents

1. Run `python docs-boilerplate/validate.py --selections docs/selected.toml` from the product root (Python 3.13+).
2. Read [the profile template](templates/PROFILE.md) at this stage. Substitute `{{field}}` from the typed values. Join lists with comma and space. Format service modes in sorted service order as `name=mode` joined with comma and space. Copy ordinary lines. Include text between `<!-- if guard -->` and `<!-- end -->` only when the named registry guard is active. Drop guard markers and trim outer whitespace. This applies equally to a heading and its body, a fragment, a table row or an example. The resulting `docs/PROFILE.md` is a mechanical record; write product explanations in the other docs.
3. For each enabled registry document, write the actual contract, product decisions, setup and verification the operator needs. Write core documents for every profile. Keep proposed implementation labeled as such. On profile changes, reconcile stale docs and links and preserve historical decisions in the log.
4. Run `python docs-boilerplate/validate.py --product .` after rendering. It checks required files, inactive registered documents, exact profile content, unexpanded template syntax and provenance. Review prose manually for unsupported claims, stale examples, tradeoffs and accuracy. Run `python docs-boilerplate/validate.py` on its own to check the master.
