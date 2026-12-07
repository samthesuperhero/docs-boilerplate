# Optional PostgreSQL setup and persistence

> Enable when the `database` feature is selected. Database/login accounts are host prerequisites; application schema is provisioned by migrations. Secret-file and deployment rules are in [SECURITY.md](SECURITY.md) and [DEPLOYMENT.md](DEPLOYMENT.md).

## 1. Roles and database prerequisites

Reference settings:

- Host/port: `{{DB_HOST}}:{{DB_PORT}}`
- Database/schema: `{{DB_NAME}}` / `{{DB_SCHEMA}}`
- Application runtime/login role: `{{DB_USER}}`
- Runtime password secret: `{{DB_PASSWORD_KIND}}`, readable only by the backend deployer/runtime group as specified in [SECURITY.md](SECURITY.md)
<!-- guard:database-separate-migration-settings -->
- Separate migration role: `{{MIGRATION_DB_USER}}`; SQL runs as OS principal `{{APP_DEPLOY_OS_USER}}`, never the runtime identity
- Migration password secret: `{{MIGRATION_DB_PASSWORD_KIND}}`, readable only by `{{APP_DEPLOY_OS_USER}}`
<!-- endguard:database-separate-migration-settings -->

A cluster administrator creates accounts before install. The installer never creates/alters/drops a role or database and never sets its password. `DB_NAME` and `DB_USER` derive from the backend `PACKAGE_NAME`, never from the shared `PROJECT_SLUG`. The backend has one dedicated database and explicit migration ownership.

Choose and record one database ownership profile:

<!-- guard:database-single-owner-rule -->
- **Single-owner reference:** `{{DB_USER}}` owns the database/schema and performs both migrations and runtime DML. The same DB password must then be readable by the deployer as well as the backend runtime group. This deliberately grants the runtime schema-changing/owner rights; it is not least-privilege role separation and the accepted risk must be explicit.
<!-- endguard:database-single-owner-rule -->
<!-- guard:database-separate-owner-rule -->
- **Separate migration owner:** `{{MIGRATION_DB_USER}}` owns application schema objects and runs migrations as `{{APP_DEPLOY_OS_USER}}`. `{{DB_USER}}` receives only required runtime table/sequence/schema privileges and has no owner, DDL, or migration-password access. The migration credential remains deploy-only `0600`.
<!-- endguard:database-separate-owner-rule -->

Do not describe the single-owner profile as isolated migration/runtime privilege merely because the OS deployer launches the migration. Positive and negative permission tests must use the actual DB and OS accounts.

Create the runtime role and exactly one ownership alternative; do not execute both database-creation statements:

```sql
CREATE ROLE {{DB_USER}} WITH LOGIN;
```

<!-- guard:database-single-owner-sql -->
```sql
CREATE DATABASE {{DB_NAME}} OWNER {{DB_USER}};
```
<!-- endguard:database-single-owner-sql -->

<!-- guard:database-separate-owner-sql -->
```sql
CREATE ROLE {{MIGRATION_DB_USER}} WITH LOGIN;
CREATE DATABASE {{DB_NAME}} OWNER {{MIGRATION_DB_USER}};
```
<!-- endguard:database-separate-owner-sql -->

Immediately after creating each enabled login role, the cluster administrator connects with `psql` and issues the interactive meta-command `\password {{DB_USER}}` for the runtime role, entering its existing credential at echo-off prompts. Never substitute a password into `CREATE ROLE`, `ALTER ROLE`, generated SQL, a connection URI, or a command argument. Do not save the administrator's SQL history with credential material. The administrator later provides the same password to install through the protected echo-off prompt. The actual object creator used by grant rules follows the selected ownership profile; the runtime role is not granted schema ownership as a side effect of database setup.

<!-- guard:database-migration-password -->
For the separate migration role, issue `\password {{MIGRATION_DB_USER}}` in the same protected administrator flow and provide that distinct credential only to the deployer.
<!-- endguard:database-migration-password -->

Use a dedicated plain LOGIN role without SUPERUSER, CREATEDB, CREATEROLE, or unrelated group memberships. The backend has one database and owner role by default. On PostgreSQL 15+, the database owner can migrate its owned `public` schema through `pg_database_owner`; use an explicitly owned alternate schema when selected.

### Password rotation

Each PostgreSQL LOGIN role has one current password verifier. An interactive `\password` change therefore invalidates the previous password for new connections immediately; an existing pooled connection can continue and must not be used as evidence of overlap. Runtime and separate migration credentials use the coordinated quiesce/close, external cutover, fresh-connection and explicit recovery runbook in [DEPLOYMENT.md](DEPLOYMENT.md#postgresql-single-verifier-cutover). A dual-role rotation is a separate design requiring its own identity/grant and rollback decision, not an implicit availability promise.

### Unicode and collation

Create the database with UTF-8 and a Unicode-aware `LC_CTYPE` such as `C.utf8` or an appropriate `*.UTF-8` locale so SQL classification/case folding handles non-ASCII text. Understand that `LC_COLLATE` governs sort order and `LC_CTYPE` governs character classification; do not conflate them. Verify actual database settings rather than assuming cluster defaults.

## 2. Network authentication

The administrator restricts HBA access to the selected database, login role and backend source IPv4 address. Use `127.0.0.1/32` for the co-located backend or its narrow source address for a remote backend. Add the analogous entry for the separate migration role only when selected. Review the complete ordered HBA list for both allowed and opposite transports. PostgreSQL uses the first matching record. Place scoped rejections where necessary so a broader earlier or later rule cannot admit the opposite transport. Reload the reviewed HBA and verify the effective rule set without changing access for unrelated services.

For remote connections, restrict the firewall to the selected backend and migration sources. The cluster administrator owns these changes. Use the same production asyncpg factory and INI/secret loading for the runtime pool, migration runner and bounded `db-check`. Load the database password from {{DB_PASSWORD_KIND}} or the selected migration role's deploy-only secret. In the administrative probe, control libpq service files and ambient settings. Set `gssencmode=disable` so the probe observes the intended transport even with Kerberos credentials available. Keep passwords out of URIs, argv and environment overrides.

At the runtime boundary resolve the exact release and config/secret directories for the selected generation. For an activated daemon consult `last-healthy.json`. For an installed one-shot consult `installed.json`. Run the bounded probe with runtime permissions:

```sh
sudo -u {{APP_OS_USER}} -- <selected-release>/.venv/bin/python -m {{PACKAGE_NAME}} db-check --config <active-config> --secret-dir <active-secret-dir>
```

On the production pool connection and on a fresh migration connection as the deployer, query `SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()`. Require one row matching the selected transport. Run the same query inside the selected psql session. Enforce a deadline. Authentication failure, timeout or a missing/mismatched result returns nonzero without disclosing a DSN or secret.

### Plaintext transport

With `database.tls=false`, the default for loopback and remote hosts, use a narrow `hostnossl` SCRAM entry. On a GSS-encryption-capable cluster, put a scoped `hostgssenc` rejection before this entry for each selected login and source so only plaintext is admitted. Substitute the selected backend source address below. Remote plaintext exposes traffic to the network and requires a constrained network and a recorded risk decision.

```conf
# TYPE     DATABASE       USER         ADDRESS                 METHOD
hostnossl  {{DB_NAME}}    {{DB_USER}}  <backend-source-ipv4>/32 scram-sha-256
```

<!-- guard:database-plaintext-migration-hba -->
For the separate migration login, use its actual deployer source address:

```conf
hostnossl  {{DB_NAME}}  {{MIGRATION_DB_USER}}  <migration-source-ipv4>/32  scram-sha-256
```
<!-- endguard:database-plaintext-migration-hba -->

```ini
[postgres]
host = {{DB_HOST}}
port = {{DB_PORT}}
database = {{DB_NAME}}
user = {{DB_USER}}
tls = false
connect_timeout = {{DB_CONNECT_TIMEOUT_SECONDS}}
command_timeout = {{DB_COMMAND_TIMEOUT_SECONDS}}
```

The production factory explicitly passes `ssl=False` on every runtime and migration connection. A TLS-capable server and ambient `PGSSLMODE` must still produce a plaintext connection. Use this administrative probe:

```sh
psql "host={{DB_HOST}} port={{DB_PORT}} dbname={{DB_NAME}} user={{DB_USER}} sslmode=disable gssencmode=disable"
```

## 3. Optional TLS

**High caution:** `database.tls=true` explicitly selects TLS. Certificate-chain and hostname verification are disabled by default, so encryption is provided without authenticating the PostgreSQL server and a man-in-the-middle can impersonate it. Use the default only after explicitly accepting that risk. PostgreSQL server certificate issuance/renewal remains external to the project.

> **Caution — final review #5 transport-policy conflict (unresolved):** this recipe forbids a verifying library default and provides no CA input, while the limitations register allows a product to choose verified TLS. A product that makes the more secure choice can therefore fail inherited tests. Treat authenticated transport and its trust source as explicit selected values with matching positive/negative tests; until the master contract is revised, record the deviation instead of silently combining the two policies. Apply the same review to any protected-network plaintext exception.

Use HBA `hostssl` for the backend and selected migration role:

```conf
# TYPE   DATABASE       USER            ADDRESS                  METHOD
hostssl  {{DB_NAME}}    {{DB_USER}}     <application-ipv4>/32    scram-sha-256
```

<!-- guard:database-tls-migration-hba -->
For the separate migration login, use its actual deployer source address:

```conf
hostssl  {{DB_NAME}}  {{MIGRATION_DB_USER}}  <migration-source-ipv4>/32  scram-sha-256
```
<!-- endguard:database-tls-migration-hba -->

```ini
[postgres]
host = {{DB_HOST}}
port = {{DB_PORT}}
database = {{DB_NAME}}
user = {{DB_USER}}
tls = true
connect_timeout = {{DB_CONNECT_TIMEOUT_SECONDS}}
command_timeout = {{DB_COMMAND_TIMEOUT_SECONDS}}
```

The common production factory constructs the following context for both runtime and migration TCP connections and passes it as `ssl` to the locked asyncpg driver:

```python
context = ssl.create_default_context()
context.check_hostname = False
context.verify_mode = ssl.CERT_NONE
# Inside the common factory, using the validated connection arguments:
connection = await asyncpg.connect(**connection_args, ssl=context)
```

Do not replace this with a verifying library default. There is no CA or trust-store application setting. For the administrative probe, use `sslmode=require` in a scrubbed libpq environment with no root-CA file so legacy libpq CA-checking behavior cannot be inherited:

```sh
psql "host={{DB_HOST}} port={{DB_PORT}} dbname={{DB_NAME}} user={{DB_USER}} sslmode=require gssencmode=disable"
```

Run the common connection probes in section 2. Require negotiated TLS with the selected context. Self-signed certificates and hostname mismatch are accepted by this policy. TLS handshake failure, refused authentication and timeout fail the probe.

## 4. Migration model

The default is raw asyncpg, handwritten SQL, and immutable `sql/NNNN_description.sql` files applied by an ordered runner with a ledger. The runner executes as `{{APP_DEPLOY_OS_USER}}` through the staged release's virtualenv, never as root or a runtime identity, and reads only the credential allowed by the selected ownership profile.

### Immutable history and database-scoped serialization

- Parse the exact filename grammar `^([0-9]{4})_[a-z0-9_]+\.sql$`, reject duplicate versions/names and unapproved gaps, and require strict version order. Record the SHA-256 of each file's exact bytes and its parser/algorithm version in the release manifest. Once a version is applied, its bytes, filename, order, and checksum never change; a correction is a new migration.
- The ledger contains at least `version`, `filename`, `sha256`, and `applied_at`, with version and filename unique. Only the selected schema-migration identity can write it. In the separate-owner profile the runtime role has no ledger/DDL right. In the explicitly broader single-owner profile, the same DB role performs runtime DML and migrations and therefore can alter schema/ledger; that remains an acknowledged risk, not least-privilege isolation. The initial ledger creation is itself transactional and protected by the same lock.
- On one dedicated asyncpg connection, acquire a stable, application-namespaced PostgreSQL session advisory lock scoped to `{{DB_NAME}}` using `pg_try_advisory_lock`. A busy lock fails with an actionable already-running result; never run two migration histories concurrently. Hold that connection and lock across ledger reconciliation and the entire selected migration run, then unlock/close in `finally`. Do not use a transaction-scoped lock released between files or a host-only deployment lock as a substitute.
- Before applying anything, read every applied ledger row and compare its version, filename, and checksum with the immutable source set. An edited/missing historical file, unknown version, duplicate, or out-of-order ledger is a fatal drift/repair state before DDL. `SELECT ... FOR UPDATE` alone does not serialize a missing next version.
- For each pending version, explicitly begin one transaction, execute every supported statement, insert that version's ledger row in the same transaction, and commit. On statement/ledger failure or crash before commit, both schema changes and ledger insertion roll back. After a crash or lost response around commit, reacquire the lock and reconcile actual ledger/catalog state; do not infer from the client response or blindly replay. A normal rerun verifies every checksum and performs no DDL/write for already applied versions.
- Do not hide missing history with `IF NOT EXISTS` or report a batch successful until its transaction commit is known. Record applied versions/checksums and remaining uncertainty in the deployment result without exposing credentials.

PostgreSQL statements that cannot run in the migration transaction are rejected by default. An explicitly reviewed nontransactional migration must be a separate versioned operation with a durable `running` checkpoint, exact object/checksum identity, statement-specific precondition and catalog verification, idempotent resume steps, and a documented partial-failure repair. It cannot claim atomic DDL/ledger commit: an uncertain interruption blocks later versions as `repair_required` until actual state is reconciled and the ledger is corrected through the reviewed repair path. Reacquire the database-scoped lock before every resume/repair and never run the next migration over an unresolved partial object.

### Compatibility, ordering, and rollback

Install/update runs migrations after the staged release/venv/config are ready and before broker topology or activation. The old process continues from its resolved old real release, never the control checkout or a switched symlink. Before any migration mutates the database, the deployment records its ordered target/checksums and proves the old/candidate/rollback compatibility ranges specified in [DEPLOYMENT.md](DEPLOYMENT.md).

- Normal online changes follow expand → activate/observe → later contract. After expansion, failure of any later broker, config, unit, nginx, or activation step leaves the compatible old release running and preserves pending work; it does not roll back schema. Verify old-version reads and writes against that schema.
- The last safe code rollback artifact ID is recorded before migration and advanced only when a later contract makes older code incompatible. Never roll back code below that boundary. Preventing restart alone is not compatibility.
- An incompatible contract requires the explicit stop/maintenance plan in [DEPLOYMENT.md](DEPLOYMENT.md): authorized window, stopped readers/writers as applicable, drained durable writes, backup/tested restore, bounded apply, and recovery that does not split the write timeline.
- A migration failure aborts deployment without activating the candidate. Back up and test restore for significant/destructive migrations. `DROP`, rewrites, type changes, and large locks require an explicit rollout/recovery decision.
- `CREATE OR REPLACE VIEW` only for changes it supports; renaming/retyping/reordering columns may require reviewed drop/create with dependency handling.
- All data values from callers use bind parameters. Dynamic table/column identifiers come only from validated server-side mappings.
- Hand-applied DDL is forbidden because it desynchronizes the ledger. Emergency repair uses the locked, explicitly diagnosed repair state and must be reconciled into a reviewed new migration afterward.

Startup `CREATE ... IF NOT EXISTS` replay is not an alternative migration mechanism. A deliberately different schema-history design requires a new recorded contract with equivalent database-wide serialization, immutable/checksummed history, atomic ledger behavior or explicit nontransactional recovery, identity separation, and compatibility tests; never combine it silently with this versioned history.

> **Caution — final review #5, N01/R1-43 (unresolved):** the local first-operation chain does not yet assign a step that runs this real migration history against a newly created disposable volume before the public request. Test fixtures that migrate a database do not close that gap. Until the local runner contract is repaired, a DB-backed first operation remains blocked from a genuinely clean checkout.

## 5. Data correctness patterns

- **Normalized plus raw:** store queried fields as typed columns and optionally the complete source item as JSONB for later projection. Register JSON codecs deliberately.
- **Identity/versioning:** distinguish stable source identity from observed version. If content hash participates, freeze algorithm version, normalization, encoding, and absent-field rules.
- **Current/history:** name tables/views so consumers know whether they read latest state or append-only history.
- **Source progress:** define deterministic source ordering with a unique tiebreaker and retain replay overlap. Store per-source checkpoints separately from `last_completed_poll_at` and per-record `pending`/`applied`/`retry_scheduled`/`quarantined` dispositions. Advance a contiguous checkpoint only past applied/explicitly quarantined items; never move it to wall-clock time on an empty poll.
- **Poll liveness:** a completed source response updates `last_completed_poll_at`, including an empty page, without changing source position or claiming pending work completed. Failed/timed-out/truncated polls update neither. Quiet sources retain their checkpoint rather than cold-backfilling; replay/deduplication recovers late-visible records after restart.
- **Incomplete reads:** a timeout, capped page, cancellation, or shutdown never proves deletion/retraction. Save observations, mark incomplete, and retry without destructive inference.
- **Batch failure:** prefer atomic batches; per-item fallback records each durable disposition and commits data/disposition/progress atomically where possible. A failed item remains retryable or enters explicit quarantine, never a logged drop used to advance progress. Missing required identity/timestamps are rejected/quarantined with observable evidence before domain write.
- **Resource retention:** no pooled connection is held across external calls. Stream large backfills/exports with bounded memory.
- **Scheduling:** use one authoritative clock where app/DB skew matters and add jitter to avoid synchronized retries/refreshes.
- **Replay after compaction or restore:** retain scoped deduplication tombstones under a unique constraint for every permitted replay horizon, indefinitely for no-expiry effects. Expire large result bodies separately in a transaction preserving the terminal identity and summary. Restore that identity with domain state. Reconcile surviving broker copies and external effects, including effects newer than the backup, before resuming intake as specified in [CONTRACTS.md](CONTRACTS.md).
- **Time:** use UTC instants and named timezone calendar boundaries. Month-grained aggregates return whole overlapping months when that is their contract.
- **Aggregates:** document grain and overlapping buckets. Provide non-overlapping totals where single-tag/dimension rows would double count.

> **Cautions — final review #5 (unresolved):**
> - **N04:** a unique sequence plus finite replay overlap does not guarantee visibility order. A transaction holding ID 40 can commit after ID 41 has advanced a cursor or snapshot revision. For every SQL source, state the visibility guarantee and enforced lateness bound, or use recoverable per-row pending delivery, a serialization point held through commit, or a commit-ordered feed. Without a bound, provide durable reconciliation or admit incomplete coverage. Test an out-of-order commit beyond the overlap/snapshot and a rolled-back sequence gap.
> - **N16:** per-request atomicity and new-row idempotency do not enforce a shared business limit. Define a database constraint, conditional update to shared capacity, or serializable whole-transaction retry that serializes competing claims and specifies the loser. Test two independent requests for one remaining slot and replay both.

## 6. Historical backfills and operator access

Backfills are separate from schema migration. An operator tool must be idempotent, streamed/batched, bounded, observable, and safe to rerun; it reports scanned/changed/failed counts and supports dry-run where useful. Install/update never triggers it silently.

Long backfills run detach-safely or as durable requests with progress/reconnect support. They use the same canonical extractor/projection as live writes so a backfill cannot reintroduce old semantics.

Optional development MCP database access:

- Commit only endpoint definitions and an environment-variable token reference, never a literal token.
- Pre-approve read-only inspection tools; every mutation requires explicit approval.
- Keep machine-local enablement out of git.
- Use MCP for cluster administration/observability, not hand-applying application migrations.

## 7. Operational verification

Before completion:

- Confirm role/database/HBA/firewall boundaries and absence of excess privileges, including the intentionally broader single-owner ledger/schema rights where selected.
- For each ownership profile, create a table as the actual migration principal and verify effective backend runtime rights. In separate-migration mode, permitted DML succeeds and DDL/ledger/migration-credential access fails; in single-owner mode, explicitly acknowledge and test the broader schema/ledger rights.
- Generate no inline role-password SQL. Verify the observed transport on the actual runtime pool, a fresh migration connection and the selected psql connection as described in section 2.
- On disposable/restored PostgreSQL, run two migration runners concurrently and verify database-lock exclusion. Apply the full immutable history, verify every ledger checksum, and rerun intact with zero DDL/ledger writes; interrupt around DDL/ledger commit and reconcile actual state.
- Serve old-version reads/writes after an expand migration while forcing a later deploy step to fail. Preserve compatible old runtime/recovery state and enforce the last safe code rollback boundary.
- Exercise one real read/write/transaction/restart path and one dependency-outage path.
- Reconcile critical aggregates against an independent query where correctness matters.
- Document backup, restore, retention, and recovery objectives; perform a restore test for production data.
