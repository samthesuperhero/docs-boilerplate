# Optional external integrations

> Include this document when any of `ai`, `vector_store`, `diagnostics`, or `upstream_schemas` is selected. Apply the manifest's section guards and retain only selected sections. Core services and each individual profile must import, install, and validate without unrelated profiles.

| Selection | Included capability | Required conditional inputs | Explicitly not implied |
| --- | --- | --- | --- |
| `ai` only | Async provider client and provider response schemas; default inference-only scope | Nonempty `{{AI_PROVIDER_BASE_URL}}`, `{{AI_MODEL}}`, provider token kind/value, and per-flow outbound-field registry | Vector client/collection, diagnostics, upstream mirror, Telegram, DB migration, or a state-changing tool executor unless `ai.action_mode=proposed_actions` is explicitly selected |
| `vector_store` only | qdrant-client with selected read-only/read-write access | URL/collection; HTTP or HTTPS scheme plus `{{QDRANT_API_KEY_KIND}}` credential when `auth=api_key` | AI provider token/model, Telegram session, SQL migration, diagnostics |
| `diagnostics` only | Protected raw capture and idempotent trace configuration | Protected path/retention/rotation policy and explicit enablement | AI/vector clients, credentials, schemas, external calls, DB migration |
| `upstream_schemas` only | Versioned upstream reference/schema registry | Upstream provenance/version/constraints and direct schema dependencies actually imported | AI/vector clients or tokens, provider calls, Telegram, DB migration |

## 1. Async HTTP provider pattern

Use raw aiohttp for provider HTTP JSON APIs unless a recorded decision selects another client. The adapter owns request construction, authentication, timeouts, retries, response validation, redaction, and translation to domain models. `{{AI_PROVIDER_BASE_URL}}` selects the transport: `http://` uses plaintext and `https://` enables TLS. With HTTPS, certificate-chain and hostname verification are disabled by default; this accepts man-in-the-middle risk and must not silently inherit a library’s verifying default.

> **Cautions — final review #5 (unresolved):**
> - **N06:** the outbound-field registry currently names the initial provider/model, not every redirect destination. aiohttp normally follows redirects, and 307/308 can resend an approved POST body and credentials to an unapproved origin. Disable automatic redirects on credentialed/data-bearing calls or approve every hop before resending; test a synthetic cross-origin redirect and require no body or credentials at the second origin.
> - **Transport policy:** the non-verifying default conflicts with the register's allowance for verified TLS and supplies no trust-source input. Make authenticated transport/trust an explicit product selection with matching tests, or record the protected-network exception and deviation; do not claim peer authentication from HTTPS alone.

Reference AI settings:

- Base URL: `{{AI_PROVIDER_BASE_URL}}`
- Model: `{{AI_MODEL}}`
- Credential secret kind: `{{AI_TOKEN_KIND}}`
- Request timeout: `{{HTTP_TIMEOUT_SECONDS}}`

When `ai=true`, blank or whitespace-only base URL/model values are validation errors before rendering; the default empty strings mean missing, never “configured empty”. When `ai=false`, all three AI-specific settings and its provider credential are dormant and no prompt/import/schema vendor step remains.

Requirements:

- Send bearer/API credentials only through the documented header; never in URL, INI, logs, or frontend.
- Use one credential per service/environment where supported to limit blast radius.
- Declare provider/model in non-secret config and keep exact request/response JSON Schemas with the adapter or versioned reference package.
- For every provider flow, declare an approved outbound-field registry: source, public field name, type, classification, transformation/redaction, destination provider/model, and retention basis. Retrieval is first scoped to the acting user's current authority; a deny-by-default projector then copies only approved fields into a typed request. Never serialize a whole record, raw retrieved corpus, credentials, excluded tenant/private fields, or arbitrary model-requested context. Test the actual serialized request, not only its schema.
- Use `Content-Type: application/json`, explicit accept handling, bounded total/connect/read timeouts, and response-size limits where practical.
- Retry only idempotent calls and transient network/429/5xx conditions with capped exponential backoff/jitter. Honor `Retry-After` as a floor and apply an overall deadline. Never retry invalid auth or schema errors blindly.
- Treat non-JSON success, unexpected content type, truncated response, and schema drift as distinct diagnostics.
- Validate responses by status and discriminator. Do not quote secret response values in validation errors.
- Keep provider-specific shapes out of core domain contracts unless deliberately versioned.

An OpenAI-compatible or DeepInfra-style HTTPS inference endpoint is a valid reference profile. No vendor SDK is mandated. LLM, embedding, and reranking roles may use different models; record selection and input/output limits instead of hiding them in prose.

The default `ai.action_mode=inference_only` treats retrieved text, prompts, tool-shaped text, and model output as untrusted data. It exposes no model-driven domain mutation, tool executor, shell/SQL/browser/broker capability, or authority-bearing credential beyond the provider client. Persist only the explicitly declared inference request/result/audit data; a schema-valid action-looking response is displayed or returned as inference, never dispatched. Prompt instructions cannot expand the outbound-field registry or this scope.

### AI-assisted action proposals

This subsection is retained only for the explicit `ai.action_mode=proposed_actions` selection. Model output is a typed **proposal**, never an authenticated command. For each flow:

1. Define a closed server-side action registry with exact argument schemas, permitted resource classes, risk/confirmation requirements, and idempotency behavior. Do not dispatch arbitrary tool names, URLs, SQL, code, model-selected roles, or model-selected accounts/tenants.
2. Bind the durable proposal to the acting user, authorized retrieval scope, outbound-field registry version, action/arguments/resource, content hash, model/provider identity, and expiry. The model cannot set `approved`, grants, actor identity, or its own authority decision.
3. An independent policy component—not the model adapter or a schema validator—re-reads the acting user's current grants and resource state immediately before execution. It checks that the exact action is allowed for that user, the resource selector is in scope, every argument is permitted, required human confirmation/CSRF is valid, and the proposal has not expired or already executed.
4. Execute through the ordinary domain authorization/idempotency path with a stable proposal/request ID and one durable authority decision/result. Revalidate on retry and after restart; revocation or resource change fails closed without mutation. Schema-valid but unauthorized proposals produce a safe rejection/audit record and no domain state change.

## 2. Vector store profile

When `vector_store=true`, use async `qdrant-client` with:

- Nonempty URL: `{{QDRANT_URL}}`
- Backend-scoped collection: `{{QDRANT_COLLECTION}}`
- API-key secret kind when `vector_store.auth=api_key`: `{{QDRANT_API_KEY_KIND}}`
- Explicit `vector_store.access=read_only` or `read_write`

`{{QDRANT_URL}}` selects the transport independently of location: `http://` uses plaintext and `https://` enables TLS. Loopback may use `auth=none`; every non-loopback endpoint requires `auth=api_key` regardless of scheme. Reject an unauthenticated remote selection before prompting/rendering, but do not replace the configured scheme. With HTTPS, configure the real qdrant-client to leave certificate-chain and hostname verification disabled by default; this permits server impersonation and is an accepted risk. Send the key only through the client's documented API-key header. The backend deployer owns the `0640` secret file and only the backend runtime group reads it. Follow the rotation procedure in [SECURITY.md](SECURITY.md): issue externally, stage and validate the replacement, restart/verify the backend, then revoke the old key; failure preserves the old credential and release.

> **Caution — final review #5, R1-17/A06 (partial, unresolved):** the local `auth=none` projection still retains the API-key placeholder in the selection table and the settings list, although that field is registered only for `auth=api_key`. Do not invent/resolve a key to make rendering pass and do not call the profile validated while either dormant occurrence remains. Add an explicit auth-mode fragment/row guard or record the renderer limitation before using local no-auth mode.

For `read_only`, permit only declared reads/searches; no collection creation, payload writes, deletion, or migration task exists. For `read_write`, the backend owns the collection and its bounded, idempotent vector-collection migration/rebuild jobs. These are Qdrant operations, not unrelated PostgreSQL migrations. Document vector dimensions, distance metric, embedding model/version, payload schema, ID/deduplication strategy, consistency/timeout behavior, and backup. Do not silently mix vectors from incompatible models in one collection.

Qdrant payloads can contain sensitive source text and follow the selected access/log/redaction policy. Vector-only mode never requests an AI provider token or Telegram session. If embeddings come from an external provider rather than an already available/local source, select `ai` explicitly and validate its own inputs.

## 3. Schema and upstream reference management

This section requires `upstream_schemas=true`, not `ai`; an upstream-schema-only profile performs no provider request and acquires no AI/vector credential. Internal service protocols follow [CONTRACTS.md](CONTRACTS.md). Third-party response schemas and reverse-engineered references are separate versioned dependencies with no implicit SQL migration.

- Keep an upstream URL, commit/version, license/provenance, and read-only mirror policy.
- A git subtree can materialize a searchable read-only mirror in a plain clone; a submodule pointer is not equivalent. Refresh deliberately, never as an unattended side effect of install.
- Validate an upstream schema/spec version against an explicit constraint before vendoring.
- Rebase cross-file `$id`/`$ref` references into one canonical local registry. Declare `jsonschema` and `referencing` directly when imported.
- Parse schema files independently during startup so one incomplete file does not crash unrelated validation, but report missing/unknown required schemas clearly.
- Do not invent a large strict schema without reliable captures. Validate known envelope invariants instead of generating false alarms.
- Runtime validation raises diagnostics, not secret-bearing error text. Fail closed only where accepting drift would be unsafe.

## 4. Redacted operational logging

The normal structured stdout/journald stream is always redacted. Redaction is layered:

1. Denylist sensitive keys in ordinary error/metadata bodies.
2. Use an allowlist for success bodies known to contain credentials; a renamed key must not expose a token set.
3. Echo-scrub exact credentials sent on the request wherever a provider reflects them in errors, URLs, or prose.
4. Redact userinfo/query credentials from connection URLs and driver exceptions.
5. Log schema paths, missing property names, counts, endpoint, status, elapsed time, and correlation ID without logging secret values.

A fingerprint can help establish whether a long high-entropy credential rotated, but it must use a documented truncated SHA-256 form and length. Never fingerprint OTPs, short passwords, or other low-entropy values: their hashes are reversible by brute force. Short secrets are only scrubbed.

Do not log “safe” response bodies by assumption. A challenge URL can itself carry a live capability token.

## 5. Optional raw capture and trace files

Only `diagnostics=true` enables this section. Detailed diagnostics use a separate owner-only file, never the normal journal:

- Disabled by default and enabled by explicit non-secret config plus the documented restart/reload.
- Directory `0700`, files `0600`, owned by the runtime service; provisioned through [DEPLOYMENT.md](DEPLOYMENT.md).
- Bounded rotation and retention. The active file also needs a size/retention policy before production use; do not leave unbounded capture accidental.
- Raw captures containing credentials are an explicit security exception with a documented trust boundary, retention/deletion procedure, and operator warning.
- Use a bounded queue/writer off the event loop. A sink failure logs one concise warning, disables the sink, and never crashes or blocks the service.
- A correlation ID connects the redacted journal event to the protected detailed record without revealing the secret.

A logger-specific DEBUG trace must not leak into journald. Keep the normal stdout handler pinned at the configured level while the file handler accepts DEBUG only for selected loggers.

## 6. Idempotent logging reconfiguration

Logging setup may be rerun to enable, disable, change path, or re-scope diagnostics:

- Keep exactly one named normal handler and at most one named trace handler; do not duplicate handlers.
- Reset only logger levels previously raised by this setup, then apply the new requested set.
- Changing trace path closes/removes the old file handler before adding the new one.
- Disabling tracing removes/closes its handler and restores prior effective levels.
- Failure to open the file leaves tracing off and startup functional.
- Close handlers in tests, including on Windows, and restore global logger state between tests.

The shared logging helper is package-agnostic; each service supplies its own trace logger names.

## 7. Integration security and completion gate

For each enabled feature, record only its applicable requirements:

- Data classification and provider retention/training implications for AI/vector or captured sensitive data;
- For every AI flow, the approved outbound-field registry, authorized retrieval scope, and `ai.action_mode`; inference-only has no execution adapter, while proposed-actions additionally has its closed action registry and independent acting-user/resource authority check;
- Credential owner, secret kind, rotation, and revocation for AI, authenticated vector, or other explicitly credentialed backend integrations; diagnostics/upstream-schema-only has no provider credential;
- Per-connection transport selection through URL/config, with certificate-chain and hostname verification disabled by default whenever TLS is selected and the server-impersonation risk recorded;
- Timeout, retry, rate limit, quota, and cost controls for actual external calls;
- Request/response schemas and compatibility policy for AI; upstream provenance/version/constraint and canonical reference registry for upstream schemas; vector payload/collection compatibility for vector;
- Redacted normal logs always, and protected bounded diagnostics only when `diagnostics=true`;
- Failure/degraded behavior and operator recovery for the selected capability;
- Focused tests with secret-echo cases for each credential, real non-secret AI/vector smoke paths where those external services and credentials are selected, local schema/reference parsing for upstream-only, and sink failure/idempotent reconfiguration for diagnostics-only.

A disabled feature has no required token prompt, import, dependency, schema vendor step, navigation item, storage migration, or runtime task. In particular, bot-only Telegram plus vector-only selection must not acquire an AI provider token, Telegram user session, or unrelated SQL migration.
