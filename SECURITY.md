# {{PROJECT_NAME}} security and secret contract

> Security classification and identity policy. Exact install/update algorithms and managed host artifacts are in [DEPLOYMENT.md](DEPLOYMENT.md); these two documents must remain consistent.

## 1. Trust and privilege boundaries

- Run the backend under its dedicated unprivileged runtime identity `{{APP_OS_USER}}:{{APP_OS_GROUP}}`; it does not belong to a deployment group.
- The sole backend deployment principal is `{{APP_DEPLOY_OS_USER}}:{{APP_DEPLOY_OS_GROUP}}`. The deployer—not root or runtime—executes repository provisioning, backend/frontend builds, hooks, migrations, broker reconciliation, static publication, and selected Telegram user-mode login. The runtime has read/execute access only to the active release and cannot modify/rename any checkout, release, virtualenv, updater, deployment state, or ancestor.
- Root executes only the fixed root-owned host helper and grant CLI outside the checkout. The helper imports/runs no project code and exposes only typed operations governed by root-owned versioned policy/templates. Deployer-written unit/nginx candidates are non-authoritative previews; the helper independently validates typed fields and installs only its own exact rendered bytes from an immutable request snapshot. See [DEPLOYMENT.md](DEPLOYMENT.md).
- Root provisioning never needs PostgreSQL/RabbitMQ administrator credentials. Their accounts/vhosts are host prerequisites. The optional migration DB role is used by the same backend deployer; its credential is never readable by the backend runtime.
<!-- guard:security-backend-http -->
- Backend HTTP binds {{BACKEND_BIND_HOST}}:{{BACKEND_PORT}} when `http=true`; an API-only backend has no implicit public nginx/TLS profile.
<!-- endguard:security-backend-http -->
<!-- guard:security-public-ingress -->
- The reference public proxy targets {{BACKEND_BIND_HOST}}:{{BACKEND_PORT}} only when `browser_ui` selects the managed site.
<!-- endguard:security-public-ingress -->
- The browser UI is not a security boundary. The backend enforces authorization on every selected API, export, WebSocket handshake/frame, broker command, and operator tool, and owns all browser auth/session objects.
- Private keys and raw credentials stay at their authoritative source whenever possible. Export only derived public values. A bearer URL, proxy link, signed download, session cookie, or OTP is a credential.
- A privileged external integration receives only the exact filesystem/capability access it needs. Internet-facing parsers/proxies run with fewer privileges than the deployment identity and never inherit the root helper’s authority.
- Verify every ancestor directory’s owner/mode and search/read permission as each real identity. Positive readability tests must be paired with negative write/chmod/rename/removal tests outside as well as inside the unit sandbox.

## 2. Authoritative secret and host-file matrix

Reference canonical paths are flat beneath `{{CONFIG_DIR}}`. No table cell contains an actual secret. The role-named credential rows below are operator/lifecycle records; the running backend reads only the root-owned immutable copies in its selected activation generation, never these fixed files. Migration-only credentials remain deployer-only and are used through staged deploy paths rather than added to the runtime secret directory.

| Object | Reference path | Owner:group | Mode | Source/lifecycle |
| --- | --- | --- | --- | --- |
| Shared config directory | `{{CONFIG_DIR}}` | `root:root` | `0755` | Protected parent; not systemd ConfigurationDirectory |
| Backend INI | `{{CONFIG_DIR}}/{{SERVICE_NAME}}.ini` | `{{APP_DEPLOY_OS_USER}}:{{APP_OS_GROUP}}` | `0644` | Prompt/default once; safe key merge |
| INI backup/new candidate | Unique transaction path beneath `{{APP_DEPLOY_STATE_DIR}}` | `{{APP_DEPLOY_OS_USER}}:{{APP_DEPLOY_OS_GROUP}}` | `0600` | Byte backup or non-active fallback; never a fixed shared backup |
| Published activation generation | `{{CONFIG_DIR}}/activations/<activation-id>/` including INI and `secrets/` | `root:{{APP_OS_GROUP}}` | `0750` directories, `0644` INI, `0640` runtime secrets | Complete immutable release/config/credential boot selection; runtime reads only its unit-selected generation |
| Application DB password | `{{CONFIG_DIR}}/{{SERVICE_NAME}}.{{DB_PASSWORD_KIND}}` | `{{APP_DEPLOY_OS_USER}}:{{APP_OS_GROUP}}` | `0640` | Existing external credential; runtime reads only its activation copy; backend deployer manages the canonical record |
| Migration DB password | `{{CONFIG_DIR}}/{{SERVICE_NAME}}.{{MIGRATION_DB_PASSWORD_KIND}}` | `{{APP_DEPLOY_OS_USER}}:{{APP_DEPLOY_OS_GROUP}}` | `0600` | Deploy-only; separate role only when selected; no runtime read |
| Backend broker password | `{{CONFIG_DIR}}/{{SERVICE_NAME}}.{{BROKER_PASSWORD_KIND}}` | `{{APP_DEPLOY_OS_USER}}:{{APP_OS_GROUP}}` | `0640` | Existing credential for backend-derived `{{BROKER_USER}}` |
| AI provider token | `{{CONFIG_DIR}}/{{SERVICE_NAME}}.{{AI_TOKEN_KIND}}` | `{{APP_DEPLOY_OS_USER}}:{{APP_OS_GROUP}}` | `0640` | Only `ai`; existing provider credential; runtime reads only its activation copy |
| Vector API key | `{{CONFIG_DIR}}/{{SERVICE_NAME}}.{{QDRANT_API_KEY_KIND}}` | `{{APP_DEPLOY_OS_USER}}:{{APP_OS_GROUP}}` | `0640` | Only `vector_store.auth=api_key`; existing backend credential |
| Telegram API hash | `{{CONFIG_DIR}}/{{SERVICE_NAME}}.{{TELEGRAM_API_HASH_KIND}}` | `{{APP_DEPLOY_OS_USER}}:{{APP_OS_GROUP}}` | `0640` | User mode only; existing app credential; runtime reads its activation copy; login deployer reads the canonical record |
| Telegram user session | `{{CONFIG_DIR}}/{{SERVICE_NAME}}.{{TELEGRAM_SESSION_KIND}}` | `{{APP_DEPLOY_OS_USER}}:{{APP_OS_GROUP}}` | `0640` | User mode only; deployer mints the canonical record; runtime reads only its activation copy; never committed |
| Telegram bot token | `{{CONFIG_DIR}}/{{SERVICE_NAME}}.{{TELEGRAM_BOT_TOKEN_KIND}}` | `{{APP_DEPLOY_OS_USER}}:{{APP_OS_GROUP}}` | `0640` | Bot mode only; externally issued HTTP Bot API token; no Telethon or user API hash/session/login |
| Backend native-WS bearer token | `{{CONFIG_DIR}}/{{SERVICE_NAME}}.{{WS_AUTH_TOKEN_KIND}}` | `{{APP_DEPLOY_OS_USER}}:{{APP_OS_GROUP}}` | `0640` | Native bearer on backend; externally issued scoped credential; no browser session/public-origin dependency |
| Browser cookie signing key | `{{CONFIG_DIR}}/{{SERVICE_NAME}}.{{SESSION_SIGNING_KEY_KIND}}` | `{{APP_DEPLOY_OS_USER}}:{{APP_OS_GROUP}}` | `0640` | CSPRNG generated only for `browser_ui.session_mode=signed` |
| Signing-key retirement ledger and lock | `{{CONFIG_DIR}}/{{SERVICE_NAME}}.session-key-retirement` and `.lock` | Ledger `root:{{APP_OS_GROUP}}`; lock `root:root` | Ledger `0640`; lock `0600` | Signed mode only; non-secret per-`kid` retirement and monotonic high-water state outside activation generations; root helper alone writes, runtime reads fresh |
| Browser credential store | `{{CONFIG_DIR}}/{{SERVICE_NAME}}.browser-users` | `root:{{APP_OS_GROUP}}` | `0640` | Root-only management CLI; backend read-only group access |
| Browser credential-store lock | `{{CONFIG_DIR}}/{{SERVICE_NAME}}.browser-users.lock` | `root:root` | `0600` | One never-replaced lock serializes the whole root CLI read/modify/write |
| Browser session/revocation registry | Beneath `{{APP_DATA_DIR}}/sessions` | Backend runtime identity only | `0700` directory, `0600` records | Server-side session IDs, per-SID revocation and expiry; account status/epoch remains in the root-managed credential store and signed-only monotonic key-retirement state in the independent root-owned ledger |
| Pending restart | `{{PENDING_RESTART_FILE}}` | `{{APP_DEPLOY_OS_USER}}:{{APP_DEPLOY_OS_GROUP}}` | `0600` | Deployer-only persistent activation debt |
| Pending nginx reload | `{{PENDING_RELOAD_FILE}}` | `{{APP_DEPLOY_OS_USER}}:{{APP_DEPLOY_OS_GROUP}}` | `0600` | Only for the selected public site; deployer-only persistent reload debt |
| Protected download root | `{{PROTECTED_DOWNLOAD_DIR}}` | Backend runtime:root-policy-selected nginx worker group | `2750` setgid directories, `0640` files | Managed-nginx profiles only; dedicated sibling outside private runtime data/deployment state; nested directories inherit the nginx group |
| Private log directory/file | Backend log path | Backend runtime identity | `0700` / `0600` | Optional protected diagnostics |
| systemd unit | `/etc/systemd/system/{{APP_UNIT_NAME}}` | `root:root` | `0644` | Validated managed artifact |
| nginx site | `{{NGINX_SITE_FILE}}` | `root:root` | `0644` | Validated tri-state baseline-aware managed artifact |
| TLS private key | `{{TLS_PRIVATE_KEY_FILE}}` | Host certificate owner | Host policy, no group/world write | Host prerequisite; contents never copied |

Before any existing secret is read or any prompt/write occurs, expand every active row above—including migration, signing, credential-store/lock, signed-key-retirement-ledger/lock, and generated/minted files—into its canonical operator path, staged path, generation-relative activation-copy path, and canonical parent identity. Validate the generation layout symbolically before prompting and verify every concrete destination once all runtime credential generations determine the activation ID. Validate the full managed-file inventory, not just the suffix grammar. **The reference has no intentional credential-path aliases.** If DB and broker kinds resolve to one path within any generation, preflight fails without reading the existing file, prompting, or changing the host; a nonempty old file can never satisfy the second credential silently.

An instantiated exception requires an explicit reviewed entry in `host_validation.intentional_secret_aliases` in [boilerplate.toml](boilerplate.toml), naming the single logical credential, canonical path, identical owner/group/mode, complete reader set, one writer, one generation, and one rotation/revocation lifecycle shared by every reference. Different credentials, trust domains, or lifecycles cannot be aliases. Unlisted collisions and symlink/canonical-parent aliases remain fatal even when their lexical suffixes differ.

Live INI files are world-readable by design and MUST NOT contain passwords, tokens, private keys, session strings, credential-store records, secret-bearing URLs, or raw sensitive payloads. INI backups/candidates are deployer-only even though they should contain no secrets. Canonical operator secret files are deployer-owned; published runtime activation secrets are root-owned and runtime-group-readable. Neither is writable by the runtime, and the root-owned config parent prevents entry replacement. Secret values never appear in environment overrides, systemd `Environment=`, command arguments, nginx config, source, fixtures, frontend, or logs.

Externally managed public certificate paths may live in config. TLS private-key contents never enter the repository.

## 3. Prompted, generated, and minted secrets

Resolve the lifecycle by ownership:

- **Prompted/external:** DB, broker, provider, and third-party credentials already exist elsewhere. Install never generates a value it cannot set on the external account. Database administrators create LOGIN roles without a password clause and set/rotate their passwords through interactive `psql` `\password`; credentials never enter generated SQL, shell history, argv, or connection URIs.
- **Generated/service-owned:** cookie signing or local encryption keys may be generated with `secrets`/a CSPRNG because the service owns both generation and use. Rotation behavior and session invalidation are documented.
- **Minted/interactive:** a Telegram session or similar delegation is created by an explicit user login and then stored through the same protected writer.
- **Derived/stored user records:** password hashes and grants are managed by a dedicated root CLI, not echoed or stored as plaintext.

Prompted, generated, and minted write paths use the same atomic protections.

## 4. Secret file lifecycle

Creation/replacement MUST:

1. Read prompted values from a real terminal with echo disabled and confirmation. Refuse if echo cannot be disabled. Never read secrets from argv.
2. Fail clearly for missing required values under `--non-interactive` or no terminal. EOF never counts as input/consent; retries are bounded.
3. Stage complete, flushed credential files in the deployer-only transaction directory using owner-only temporary files, no-follow checks and same-filesystem atomic replacement. Keep the candidates owner-only throughout staged validation and deferral. Migration credentials remain deployer-only `0600`.
4. During activation the root helper constructs and atomically publishes the complete unselected runtime generation, using the declared final ownership and modes. Its fixed final-path check drops to the service UID, GID and supplementary groups and clears privileged capabilities and descriptors before executing the sealed application. Only after that check passes may it reconcile the canonical operator files by atomic replacement and install the unit selecting the validated generation. The helper receives no credential value in argv.
5. Refuse symlink destinations and suspicious path swaps. Do not follow a planted link or chmod its target. Verify the runtime can read only its intended files and cannot write/chmod/remove/replace them.

A nonempty existing secret is never re-read for prompting, echoed, or overwritten by ordinary install/update. An empty file counts as missing/interrupted state. Reset/rotation obtains and validates a staged replacement before discarding the old value; if replacement cannot be obtained, the old value remains intact. Active replacement occurs only in the selected activation transaction, never during deferred staging.

Values gathered before the deployment lock are provisional. After acquiring/reacquiring the lock, re-read the canonical path, no-follow file identity, existence/nonempty state, non-secret generation, and intended create/reset action before retaining any prompted value. If another installer created or replaced the credential, discard the stale input and reclassify it as existing without reading/displaying or overwriting it. A reset names the generation it observed and proceeds only when that generation still matches; a mismatch is a conflict preserving the intervening write. Apply the same check after crash recovery and before committing any staged generation.

### Credential rotation registry and ownership

Every enabled credential has a registry entry before its first rotation. The reference activation default is a backend restart: reload is allowed only for a client explicitly designed to retire every old pool/connection and prove use of the new generation. `--check`, reading the replacement file, or a fresh CLI process alone never proves that the running backend has stopped using its old credential.

| Credential | Activation owner and effective point | Fresh authenticated proof and old-credential authority |
| --- | --- | --- |
| Application DB password | Single-verifier coordinated cutover under [DEPLOYMENT.md](DEPLOYMENT.md#postgresql-single-verifier-cutover): quiesce/close the old pool, let the administrator change the verifier, then restart the backend with the new activation. | PostgreSQL has one current password verifier, so old/new overlap is impossible. Prove a real bounded query through a newly created runtime pool. The password change itself invalidates the old password for new connections; there is no later independent old-password revocation step. |
| Migration DB password | Use the same single-verifier cutover without an unrelated runtime restart; effective on the next fresh deploy-only migration connection. | Stage the proposed value, record the external cutover, close old deployer clients, and open a fresh connection as the backend deployer through the staged release for the intended migration/ledger check. Recover with either the administrator-restored old password or the retained new password as explicitly selected. |
| Backend broker password | Restart backend so its channel, connection, and pools are replaced. | Authenticate a new AMQP connection and passively verify its owned topology as the backend runtime. The broker administrator owns old-password revocation. |
| AI provider token | Restart backend by default; a reload requires an explicitly tested client-generation boundary. | Make a bounded real provider request using only the approved outbound fields. The provider administrator revokes the old token. |
| Vector API key | Restart backend after a read-only replacement-key probe. | Authenticate a fresh selected read/search through the new backend runtime client. The vector-service administrator revokes the old key. |
| Telegram user API hash | User mode creates and validates a replacement delegated session through the normal staged-login owner; do not treat an API-hash overwrite as a live-client reload. | Reconnect and verify the authorized Telegram identity. Telegram's authorized session/client management controls prior delegations. |
| Telegram user session | Restart or explicitly reconnect the sole session-owning backend after the staged reset/mint flow. | Read the authorized identity through the new client. The user revokes an old authorization through Telegram when required. |
| Telegram bot token | Restart/reconnect the HTTP Bot API bot-owning backend. If the issuer supports only revoke-and-reissue, record the resulting interruption instead of promising overlap. | Verify the replacement through the real adapter's bot identity endpoint. BotFather's revocation/reissue behavior determines when the old token stops working. |
| Native-WS bearer token | Restart backend so every old client/pool is retired; reauthentication still applies to each new handshake. | Perform a fresh authorized native handshake using only the replacement; the credential issuer owns old-token revocation. |
| Public-site TLS private key/certificate | The external host certificate owner reloads nginx under the host lock; the application secret writer does not copy the private key or restart an unrelated unit. | Confirm that nginx reloaded and the intended HTTPS route responds. The project does not validate chain/hostname, change certificate identity, or manage CA revocation. |
| Browser signing key, only for `browser_ui.session_mode=signed` | Stage the new `kid` in the backend keyring before retiring the old key; advance the independent retirement ledger only through the root helper. Opaque mode has no such registry entry, keyring, or ledger. | A new-`kid` session works; old-`kid` rejection and socket closure follow section 5. The independent ledger is the monotonic local retirement authority and the keyring supplies key material; ordinary activation rollback cannot restore a retired `kid`. |

The root-managed browser credential store is not a runtime secret file: password reset/account disable follows the atomic `auth_epoch` transition in section 5 rather than a service-secret restart rule. Outbound TLS context changes activate only through the backend client restart/reload boundary that retires every old connection.

The durable rotation record contains only the canonical credential ID/path, backend unit, activation method, transaction and non-secret generation IDs, desired/activated phase, verification evidence, and external-revocation status. It contains no credential bytes, reversible encoding, or secret digest. Replacing a file increments its generation and records activation debt even when no INI/unit diff exists. An issuer that cannot keep old and new credentials valid simultaneously requires an explicit revoke-first interruption decision; ordinary rotation must not silently assume either overlap or revocation. Local validation can never prove that an externally owned old credential was revoked.

> **Cautions — final review #5, R1-35/N03/N08 (unresolved):**
> - **Native bearer:** an external issuer's revocation record does not change a locally compared token in an old activation. Code rollback can therefore restore a retired credential. Define the handshake's actual authority and a rollback-independent local minimum eligible generation, or a fresh issuer check with cache/unavailability behavior. Acceptance rotates A→B, rolls back, and requires A to remain denied with a declared established-connection deadline.
> - **RabbitMQ internal users:** replacing the single password verifier is itself old-password revocation; there is no later independent password change. Coordinate replacement, fresh login proof, closure/reconciliation of old connections, backlog, and activation failure with the administrator. Keep a separate branch only for authentication backends that genuinely support overlapping credentials.

<!-- guard:security-vector-rotation -->
For a remote Qdrant API key, `--reset-secret {{QDRANT_API_KEY_KIND}}` follows this registry and [DEPLOYMENT.md](DEPLOYMENT.md): the administrator issues the replacement externally, the backend deployer stages it without printing it, a read-only probe validates it, and activation restarts the backend. The old key is revoked externally only after healthy replacement activation. Failure preserves the last-healthy release and whatever old-credential validity the external authority still provides; no AI token or unrelated migration is involved.
<!-- endguard:security-vector-rotation -->

When browser authentication selects the root-managed credential store, its root-only user-management CLI preserves password hashes/grants not being changed and validates logins/roles. It locks `{{CONFIG_DIR}}/{{SERVICE_NAME}}.browser-users.lock` from the matrix. Hold exclusive `flock` across the complete read → validate → modify → atomic-write → re-read sequence. The lock inode is never replaced. A unique root-only backup and root-owned config parent protect recovery; the backend runtime can read but cannot edit its store or lock. Account status/`auth_epoch` changes take effect through the fresh reads and revocation deadlines in section 5; the runtime session registry never becomes a competing account-status authority.

## 5. Authentication

Resolve `browser_ui.session_mode` through selected values and record it in the product docs. The deterministic default is `opaque`; `signed` is an explicit alternative. The same resolved inventory drives secret prompts/files, runtime readers, root writers, rendering, and tests:

<!-- guard:security-opaque-session -->
- **`opaque`:** random high-entropy server-side token whose protected server-side record maps to a session ID and account; raw tokens never enter logs or ordinary data snapshots. The backend and its deployer use the session registry, and the root CLI owns account records. No signing key, keyring, or key-retirement ledger is generated, prompted, installed, or rotated.
<!-- endguard:security-opaque-session -->
<!-- guard:security-signed-session -->
- **`signed`:** HMAC or stronger authenticated representation with the generated backend-deployer-managed, backend-runtime-readable `{{SESSION_SIGNING_KEY_KIND}}` key from the matrix. It contains at least a random `sid`, account ID, `auth_epoch`, `kid`, issued-at, and absolute expiry; no authorization grants are trusted solely from mutable client data. The backend deployer owns key staging/rotation, the backend runtime reads the protected keyring plus independent root-owned retirement ledger, and the root config parent prevents replacement by the runtime.
<!-- endguard:security-signed-session -->

Both representations use the server-side session/revocation registry from the matrix. A stateless signature-only cookie is not an accepted browser-session profile. Every authenticated HTTP request checks credential integrity/expiry and freshly reads the SID's registry record plus account status/`auth_epoch` in the authoritative root-managed credential store. Signed mode additionally reads its activation keyring and the independent retirement ledger and enforces the most restrictive `kid` state; opaque mode has no such read. Fresh grant lookup alone cannot revive or preserve a revoked session. The backend uses one authoritative registry/account/key/retirement state, and a required state-read failure fails closed with 503 rather than accepting an unverified credential.

The reference invalidation semantics are:

| Operation | Durable transition and HTTP deadline | Already-open WebSocket deadline |
| --- | --- | --- |
| Logout | Commit `revoked_at` for the presented `sid` before the logout success response and cookie clearing. Any copied credential with that SID is rejected with 401 on its next HTTP request; other account sessions remain valid. | Close the revoked SID's sockets within 5 seconds with an authentication-required close; do not wait for cookie expiry. |
| Account disable or password reset | Atomically advance the account's `auth_epoch` with disabled/reset state in the authoritative root-managed credential store before returning success. That one epoch transition invalidates every old session without a cross-store enumeration; every old SID/epoch is rejected with 401 on its next fresh account read. Re-enabling does not restore old sessions. | Close every affected socket within 5 seconds of the account-state commit. |
| Signing-key rotation | Stage and activate the new `kid` in the backend keyring first. At old-key `retired_at` committed in the independent root-owned retirement ledger, every credential using that key is rejected with 401 on the next request, with no post-retirement grace. The activation keyring and ledger disagree in favor of the most restrictive retirement state. A suspected compromise retires the old key immediately rather than waiting for routine rollout. | Close sockets authenticated by the retired key within 5 seconds of `retired_at`. |
| Absolute/idle expiry | Reject at the recorded deadline on the next request, regardless of a valid signature or a copy retained elsewhere. | Close by the same expiry deadline; no heartbeat extends absolute lifetime accidentally. |

Revocation notifications are a latency optimization, not the sole enforcement: each socket also checks the registry on relevant events and on a timer of at most 5 seconds, then closes with 1008 and requires reauthentication. Revocation records remain until every affected credential's absolute expiry plus the declared audit-retention period; compaction cannot resurrect an expired/revoked SID or old account epoch. Logout is CSRF-protected and idempotent at the transport layer, but its success is never reported until durable revocation has committed.

<!-- guard:security-signed-retirement-ledger -->
### Rollback-monotonic signed-key retirement

The ledger and never-replaced lock from the matrix live outside `activations/` and are not selected or restored by ordinary code/configuration rollback. The root helper is their only writer. Under the lock it reads the current ledger, rejects a lower sequence/minimum eligible key generation or removal of a retired `kid`, writes only the monotonic successor, flushes and atomically replaces the ledger, then re-reads it. The ledger contains no signing-key bytes or reversible credential material. The runtime has read-only access and every signed HTTP authentication, WS handshake and periodic socket revalidation combines it with the activation keyring using the most restrictive retirement state. Missing, unreadable, malformed or regressing required state fails closed with 503; socket checks retain the five-second deadline.

Before committing a retirement, activate and prove a ledger-capable release with at least one currently allowed signing key and record the **session-auth rollback floor**. Remove any release that cannot enforce the ledger from the eligible rollback set. A rollback must select a ledger-capable binary and an activation containing a currently allowed key; otherwise block rollback or fail signed authentication closed rather than revive an old `kid`. Retirement state is not included in the activation ID, so a continuously advancing ledger does not create activation debt. Backup/restore reconciliation takes the maximum valid retirement high-water before accepting traffic and never decreases it to match older code or key material.

> **Caution — final review #5, N07 (unresolved):** taking the maximum available ledger high-water cannot recover a retirement when every surviving copy predates it. Restoring an older session registry can likewise erase `revoked_at`, and restoring the account store can rewind `auth_epoch`. Do not treat internally consistent restored state as current authority. Specify independently recoverable revocation evidence or block intake until authority is reconciled and prior sessions are invalidated/fresh trusted material is established. Test pre-logout account/session restoration and a pre-retirement ledger with no newer trusted copy; opaque and signed modes require separate cases.
<!-- endguard:security-signed-retirement-ledger -->

Reference cookie `{{SESSION_COOKIE_NAME}}` is HttpOnly, Secure, SameSite=Strict or a documented Lax flow, Path=/, and uses `__Host-` rules when named that way. Session absolute lifetime is {{SESSION_TTL_SECONDS}}; idle expiry is additional if needed. CSRF defenses cover every state-changing cookie-authenticated route.

Passwords use a memory-hard password hash such as scrypt/Argon2id with unique salts and reviewed parameters. Never store/log plaintext. Login has per-account and per-effective-client-IP rate limits, bounded work, generic credential failure, and no user enumeration. Privileged identity matching is exact and case-sensitive; do not let `Admin` inherit an `admin` bypass. Prefer explicit roles over magic usernames in new designs.

Bootstrap grants are explicit. A first non-superuser account must not accidentally receive no access or universal access by accident. Legacy records have a documented migration policy rather than silently changing privilege.

## 6. Authorization and disclosure

- Default deny. Check permissions server-side on every request and resource-scoped query.
- Filter catalogs to permitted resources and independently validate a supplied resource selector. UI filtering alone is insufficient.
- Read grants fresh per request when revocation must be immediate. Re-check long-lived WebSockets periodically or on each relevant event and close revoked scopes.
- Never place trusted authorization solely in a cosmetic UI `admin` flag or a client-supplied storage prefix.
- Resolve public names through a server-side descriptor/allowlist. SQL values use binds; identifiers use validated server mappings.
- Choose whether unauthorized resources return 403 or the same 400/404 as unknown resources. Apply the anti-enumeration choice consistently without claiming a universal “no 403” rule.
- New accounts default to no grants unless a deliberate bootstrap role is selected. Removed resources are intersected out of stored grants.
- AI/retrieved content and model output are untrusted data, not an actor or an authorization source. Inference-only selections expose no state-changing execution path. An explicitly selected proposed-action flow independently reauthorizes every action, resource, and argument as the acting user at execution time, following [INTEGRATIONS.md](INTEGRATIONS.md).
- Outbound integration requests use a per-flow field allowlist and authorized retrieval scope. Excluded fields, credentials, unrelated tenant data, and model-requested extra context are never serialized to the provider; schema validity and a fluent explanation are not permission to disclose or mutate.

> **Caution — final review #5, N06 (unresolved):** the field allowlist must also govern the ultimate network destination. A redirect can forward an otherwise compliant request to an unapproved origin. Disable automatic redirects for provider data/credentials or independently approve every hop before resending, and verify that an unapproved second origin receives neither body nor credentials.

## 7. Transport and service-to-service security

The managed public nginx is the reference trusted ingress. An application trusts `X-Forwarded-For`/`X-Forwarded-Proto` only when the direct socket peer is an explicitly configured proxy address and network/namespace rules prevent untrusted direct access to that listener. Loopback alone is not proof of a trusted request; the deployed peer/socket permissions must enforce the boundary. At the outer managed nginx, replace any client-supplied forwarding chain with the single observed peer (`proxy_set_header X-Forwarded-For $remote_addr`), never `$proxy_add_x_forwarded_for`. If a CDN or additional proxy is selected, enumerate its exact trusted addresses, sanitize at the first trusted hop, and derive the effective client as the first untrusted address walking the validated chain from the right; do not accept a leftmost arbitrary header.

Login throttling, audit, and connection policy use only that derived effective client identity (or the direct peer when no trusted proxy is selected), never a raw request header. A missing/invalid trusted-hop result fails closed rather than pooling all callers under a spoofed/default address. Forwarded identity is not authorization, and host/scheme reconstruction uses an explicit allowlist.

<!-- guard:security-public-tls -->
- When `browser_ui` selects the reference public site, traffic uses HTTPS at {{PUBLIC_BASE_URL}} with externally managed certificate paths {{TLS_FULLCHAIN_FILE}} and {{TLS_PRIVATE_KEY_FILE}}. HTTP redirects to HTTPS and HSTS is enabled only after the HTTPS route is proven. The project does not perform certificate-chain or hostname validation.
<!-- endguard:security-public-tls -->
- TLS transport is selected independently for each connection: PostgreSQL uses `[postgres] tls`, RabbitMQ uses `[rabbitmq] tls`, and AI/Qdrant use the URL scheme (`http`/`https`). A remote hostname alone never forces TLS on or off.
- Whenever TLS is selected, certificate-chain and hostname verification are **disabled by default**. Encryption without verification permits man-in-the-middle impersonation; record the accepted risk and do not silently inherit a library’s verifying default.

> **Caution — final review #5 transport-policy conflict (unresolved):** the limitations register permits verified TLS, but the normative PostgreSQL/RabbitMQ/AI/Qdrant recipes and tests require disabled verification and expose no CA/trust input. A more secure product choice can therefore fail the inherited suite. Make authenticated transport and trust source explicit selected values with matching positive/negative tests; record any independently authenticated tunnel/protected-network exception and its failure behavior. Until the master is revised, treat this as an open design deviation, not a resolved security guarantee.
<!-- guard:postgres-plaintext -->
- PostgreSQL uses narrow `hostnossl` SCRAM rules, explicit asyncpg `ssl=False` and psql `sslmode=disable`. Check first-match rule ordering and confirm the actual transport through each production connection.
<!-- endguard:postgres-plaintext -->
<!-- guard:postgres-tls -->
- PostgreSQL uses narrow `hostssl` SCRAM rules and psql `sslmode=require`. The production SSL context sets `check_hostname=False` and `verify_mode=CERT_NONE`. Accept the server-impersonation risk explicitly. This reference supplies no CA/trust-store setting.
<!-- endguard:postgres-tls -->
- RabbitMQ selects AMQP or AMQPS through its config; AI/Qdrant select HTTP or HTTPS through their URLs. Their TLS clients default to disabled certificate verification. Remote Qdrant requires its backend-owned API key independently of the selected scheme.
- Run the documented psql probe and the backend’s bounded asyncpg probe with the real config/secret loader and selected TLS mode in clean client settings. A successful administrative psql check does not prove the backend connection works.
- Service-to-service bearer tokens are host secrets and never appear in broadcast events. Prefer scoped short-lived credentials where available.
- RabbitMQ external identities have per-identity publish/consume restrictions. Do not use the default exchange for replies where it bypasses topic permissions. See [RABBITMQ.md](RABBITMQ.md).
- Database runtime roles have only required rights. Migration credentials are not runtime credentials.

## 8. Browser, nginx, and download protections

The production site defines and tests:

- HSTS after HTTPS route validation, `X-Content-Type-Options: nosniff`, restrictive frame policy/CSP `frame-ancestors`, referrer policy, and a practical Content Security Policy;
- no unsafe HTML/eval and no untrusted URL schemes in frontend rendering;
- conservative API caching and private/no-store handling for credentials/sensitive exports;
- request/body/timeouts and rate limits appropriate to the app;
- WebSocket upgrade only on the intended route, with the exact allowed-Origin set and absent-Origin rule from [CONTRACTS.md](CONTRACTS.md), authenticated scope, bounded frames/send queues, and revision-safe reconnect;
- protected downloads only with managed nginx; backend route/resource authorization before `X-Accel-Redirect`; a dedicated root outside private runtime data with backend-runtime-writer/root-policy nginx-group setgid-`2750`/`0640` access; inherited group on every nested directory, same-directory backend temporary files followed by atomic rename, canonical containment, no traversal/symlink escape, and direct/unauthorized denial;

Any nginx location declaring its own `add_header` reasserts required security headers. Static cache policy must not override API/security policy. Host validation/rollback is in [DEPLOYMENT.md](DEPLOYMENT.md).

## 9. Logging and diagnostics

Journal/stdout is always redacted. Scrub request credentials echoed by dependencies and credential-bearing URLs. Hash/fingerprint only long high-entropy secrets when operationally necessary; never fingerprint OTPs or short passwords.

Raw capture/trace files are off by default, owner-only, rotated/retained, non-blocking, and separately approved because they may contain live credentials. Detailed DEBUG loggers do not leak into normal journal handlers. See [INTEGRATIONS.md](INTEGRATIONS.md).

Error envelopes contain safe stable codes/messages/details, not stack traces, secret values, raw SQL, or credential-bearing driver messages.

## 10. Security review gate

Before release:

- Threat-model trust boundaries, confidential data, credentials, and destructive operations.
- Under each real runtime/deployer/root account, verify intended reads and prove the runtime cannot write, chmod, rename, remove, or replace deploy inputs, migration credentials, grant stores, locks, pending records, or their ancestors. Repeat inside and outside the unit sandbox.
- Verify every build/hook/migration/login effective UID and scan repo/log/unit/nginx/frontend for secrets.
- Test auth bypass, cross-tenant/resource access, exact privileged-name matching, CSRF, and per-account/effective-client-IP rate limits. Retain a second copy of a session in the selected browser mode and prove logout, disable, password reset and expiry reject it on HTTP and close existing sockets within 5 seconds. For signed mode additionally retire its `kid`, force activation failure and code/config rollback, restore an older ledger backup, and require the retired credential to remain rejected while an allowed-key session works; incompatible rollback targets and unreadable retirement state fail closed.
- Send forged forwarding headers directly and through the trusted ingress; only the sanitized trusted-hop identity is used. Test denied/absent WebSocket origins, slow-client queue closure, and a delta concurrent with a bounded snapshot.
- When AI is selected, prove inference-only has no execution path or that every proposed action is independently authorized. Assert excluded synthetic fields never enter the actual outbound provider request and a schema-valid unauthorized action causes no state change.
- Test broker/agent isolation, default-exchange restrictions, SQL identifier mapping, and download containment.
- Inspect each connection’s URL/config-selected transport. For every TLS-enabled connection, prove certificate-chain and hostname verification are disabled by default; exercise the selected PostgreSQL transport under the matching HBA rules.
- Exercise backup/rotation/revocation for every enabled credential registry entry. Force activation failure after a synthetic external credential replacement, rerun, and prove the intended runtime opens a fresh authenticated connection with the new generation; confirm the agreed external old-credential outcome instead of inferring revocation from a local write.
- Record accepted risks and unresolved enrollment/key-recovery/encryption-at-rest choices in [DECISIONS.md](DECISIONS.md).
