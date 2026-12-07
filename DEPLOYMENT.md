# {{PROJECT_NAME}} deployment and host-provisioning contract

> **Authoritative for install/update, host files, Python selection, systemd, nginx, validation, rollback, and restart/reload debt.** MUST/SHOULD are normative. Secret classification is in [SECURITY.md](SECURITY.md); runtime shutdown behavior is in [BACKEND.md](BACKEND.md).

## 1. Scope, identities, and ownership

Backend deployable inventory:

| Object | Backend |
| --- | --- |
| Service | `{{SERVICE_NAME}}` |
| Runtime identity | `{{APP_OS_USER}}:{{APP_OS_GROUP}}` |
| Deployment identity | `{{APP_DEPLOY_OS_USER}}:{{APP_DEPLOY_OS_GROUP}}` |
| Fixed control checkout | `{{APP_CHECKOUT_DIR}}` |
| Protected deployment state | `{{APP_DEPLOY_STATE_DIR}}` |
| Active-release operator link | `{{APP_DEPLOY_STATE_DIR}}/current` |
| Active virtualenv operator path | `{{APP_VENV}}` |
| Canonical operator INI, never a boot input | `{{CONFIG_DIR}}/{{SERVICE_NAME}}.ini` |
| Unit-selected immutable activation generation | `{{CONFIG_DIR}}/activations/<activation-id>/` |
| Persistent runtime data | `{{APP_DATA_DIR}}` |
| systemd unit active reference | `/etc/systemd/system/{{APP_UNIT_NAME}}` |
| Pending activation | `{{PENDING_RESTART_FILE}}` |

<!-- guard:backend-http-topology -->
`http=true` adds the one backend listener on {{BACKEND_BIND_HOST}}:{{BACKEND_PORT}}. Without managed public ingress it remains an explicitly configured API-only listener.
<!-- endguard:backend-http-topology -->

The backend inventory always exists. `browser_ui=true` adds static assets, backend-owned browser sessions, and managed nginx; WebSockets require backend HTTP. The same backend deployment owns the UI document root, API, WebSockets, and activation state.

<!-- guard:managed-public-ingress -->
When `browser_ui` selects the reference public site, nginx proxies to {{BACKEND_BIND_HOST}}:{{BACKEND_PORT}} and `{{PENDING_RELOAD_FILE}}` belongs to the backend deployer.
<!-- endguard:managed-public-ingress -->

The backend has three distinct OS principals: an unprivileged runtime identity, one deployment identity that exclusively owns all deploy inputs, and root for narrowly scoped host operations. The runtime identity is not a member of the deployment group and cannot write a checkout, release, virtualenv, deployment-state directory, lock, update entry point, or any of their ancestors. Root and the backend deployer are the only identities allowed to change those objects; the base Python installation is root-owned. The runtime receives only the read/execute access needed for the active immutable release.

The effective identity is explicit for every operation:

| Operation | Effective identity |
| --- | --- |
| Git fetch/fast-forward, update re-exec, repository provisioning code | Backend deployer, never root or runtime |
| Source build, virtualenv creation, dependency/local-wheel installation, frontend build | Backend deployer in the staged release |
| Application build hooks and reconciliation hooks | Backend deployer; no hook executes as root or runtime |
| SQL migrations | Backend deployer, using the deploy-only migration credential when selected |
| Broker topology reconciliation | Backend deployer, using only the declared backend credential |
| Telegram user login helper | Backend deployer after the virtualenv and user-mode API inputs are ready; absent in bot-only mode |
| Long-running backend | Backend runtime identity, with no migration or grant-management rights |
| Password-hash/grant CLI | Root only; the backend runtime gets read-only group access |
| Account creation, managed unit/nginx installation, daemon-reload, service and nginx control | Root-owned privileged helper |

The privileged helper is installed at a fixed root-owned path outside every checkout and release. It is standard-library-only, imports no repository code, runs no repository hook, and accepts no secret in argv. Project install/update Python code runs as the deployer and reaches root only through this helper.

The helper has a **closed typed interface**, not a generic privileged-file installation operation. A root-owned, versioned policy and root-owned templates outside every deployer/runtime-writable tree are the sole authority for service IDs, runtime/deployer/root identities, allowed operations, service, status socket, trigger and site destinations, literal argument schemas, config/credential owners/modes, nginx route/path fields, and nginx worker identity/group. The permitted operations are enumerated explicitly: reconcile identities/directories, render/verify service, companion socket/trigger or nginx previews, publish a complete unselected config/credential generation, validate its final runtime paths, advance signed-session key-retirement state monotonically when selected, commit an active unit/socket/trigger/site, control enablement/start/restart, and reload nginx. No operation accepts arbitrary unit/nginx directives, an arbitrary destination, or another service's identity.

Every request names its operation, service ID, policy/template revision, transaction ID, expected active generation where applicable, and typed settings. The helper reopens inputs with no-follow/regular-file checks, binds them to an immutable transaction snapshot and exact digest, validates every field against the root policy, and renders the privileged bytes itself. Deployer-produced candidates are previews only. The bytes installed are the helper's exact rendered bytes from the approved snapshot, never bytes swapped in after validation. Unknown operations, out-of-policy fields, changed candidates/digests, stale policy revisions, and cross-service ownership fail without mutation. Helper/policy/template changes require a separate root-reviewed bootstrap action.

For `validate-final-runtime`, the helper accepts the policy service ID and authorized transaction/selection identities. It resolves the sealed executable, runtime account, actual supplementary groups, working directory, and fixed `--check --config <final-ini> --secret-dir <final-secrets>` argv from policy and the approved snapshot. It checks ownership/modes, then starts a bounded child with a clean environment, no inherited privileged descriptors or capabilities, and the service’s runtime groups, GID and UID **before** executing any project bytes. Test traversal and actual file opens plus denial of writes/replacement on the selected generation and its protected parents under that identity. The config check reads and validates only. It opens no dependency connections, dispatches no job and logs no secrets. Bind its success to the exact release, activation generation and policy revision. Root/deployer access checks cannot satisfy this operation.

> **Caution — final review #5, N02 (unresolved):** the clean helper environment and actual unit can disagree when supported drop-ins provide non-secret `Environment` or `EnvironmentFile` overrides. Such values can change effective behavior without changing release/INI/secret identity. Reject or strip those application overrides, or resolve them into an immutable effective configuration consumed by both helper and unit; bind its identity to status, drift, and rollback. Test a behavior-changing override through activation, external restart, and rollback.

One-time fresh-host bootstrap performs only this root-owned setup, in order:

1. From a root-owned reviewed copy, install the helper, policy, and templates; create the deployer account/group, `{{CONFIG_DIR}}`, fixed-checkout parent, and deployment-state parent. Do not execute repository/install/update code as root.
2. Create the deployer-owned fixed state directory, permanent `deploy.lock` inode, and empty fixed control checkout with final owner/modes before any deployer invocation. Until the runtime group is reconciled, keep deployment state `0700` deployer:deployment-group; the lock is `0600` and is never replaced; the empty checkout is `0700` deployer:deployment-group beneath its protected parent.
3. As the new deployer, clone/materialize the reviewed product into that existing empty `0700` control checkout. Only then may its wrapper run, perform read-only preflight, and flock the already-existing lock.
4. Normal install reconciles the runtime identity and remaining directories through the typed helper, then applies the final deployment-state runtime traversal group without changing the lock inode.

Thus repository code never needs to create its own deployer, checkout parent, state parent, or lock before it can start. Bootstrap records the exact resulting identities, paths, policy revision, owners/modes, and lock identity as its acceptance inventory.

Install/update owns the declared service objects through these boundaries: deployment identities, directories, config/secrets, versioned releases and virtualenvs, vendored contracts, schema, application-owned broker topology, units, frontend publication, and declared nginx site.

The administrator owns host daemons and external accounts: Linux distribution packages unless explicitly delegated, PostgreSQL cluster/role/database, RabbitMQ server/vhost/user, DNS, nginx itself, TLS certificate issuance/renewal, and values only a human knows. Production RabbitMQ is an existing cluster; before deployment, the instantiated project supplies its human-facing per-user/vhost/least-privilege access request and verification runbook from [RABBITMQ.md](RABBITMQ.md). Install/update MUST NOT create, alter, drop, or set passwords for external DB/broker accounts and MUST NOT request their administrator credentials.

The fixed control checkout is used only to resolve and stage releases; a running service never executes from it. Real install/update outside the declared checkout fails before mutation; dry-run may inspect and preview it. Every release is a complete deployer-owned copy beneath `{{APP_DEPLOY_STATE_DIR}}/releases/<artifact-id>`. `<artifact-id>` is a deployment-time value derived from the validated source, dependency, interpreter, contract, unit/config, and frontend-input identities, not an unresolved project placeholder. Activation renders unit paths to the release’s real absolute directory, never through `current`, so lazy imports in an old process cannot cross into a new release.

### Generation-bound boot selection

The fixed INI and credential paths in [SECURITY.md](SECURITY.md) are canonical **operator/lifecycle records**, never running-process boot inputs. Every bootable unit instead selects one immutable activation generation:

- Only after all runtime credential generations, including a required minted session, are final, `<activation-id>` is derived from the exact backend artifact ID, config generation, and every runtime credential generation. A change to any member creates a new activation ID and unit; an ID is never reused for different content.
- The root helper publishes `{{CONFIG_DIR}}/activations/<activation-id>/{{SERVICE_NAME}}.ini` and `{{CONFIG_DIR}}/activations/<activation-id>/secrets/<kind>` from the approved staged snapshot. The directory and files are root-owned, readable only through the intended runtime group, and immutable to both deployer and runtime after publication. Secret values remain only in protected files; paths are not secret.
- Publication prepares and verifies the complete generation beneath the root-owned config parent, flushes its files/directories, and atomically renames a unique fully populated temporary directory to the final activation path. An existing generation is valid only after complete inventory, owner/mode, config-digest, and non-secret generation-identity checks; it is never patched in place. Secret digests are not persisted.
- The unit contains the real release path plus literal `--config <activation-config>` and `--secret-dir <activation-secret-dir>` arguments. The backend loads only that selected generation in production and never falls back to the canonical operator paths. These arguments contain no secret values.
- Publish the complete generation unselected, pass `validate-final-runtime`, then reconcile canonical records and install the unit that selects it. A reboot before unit replacement starts the old release with its old config/credential generation; a reboot after replacement starts the new release with its new generation. Updating canonical operator files, deployment records, or `current` afterward cannot change either boot selection.
- Retain every generation referenced by active, installed, staged, last-healthy, rollback, or running-process state for the full rollback window. Cleanup only after proving the generation is unreferenced and no process has it open.

> **Caution — final review #5, N11 (unresolved):** an invalid newly published generation can permanently occupy the only activation ID derived from unchanged artifact/config/credentials. Correcting a publication mode does not change that ID, and the immutable tree cannot be patched. Define locked root-helper recovery for a provably unreferenced invalid activation—for example, preserve it under a diagnostic identity and publish a fresh complete physical generation. Retry with identical source/config/credential inputs must succeed without editing the old tree, rotating credentials, or disturbing the previous selection.

## 2. Command and state contract

Both `install` and `update` wrappers:

- are executable in git (`100755`), LF-only, run as the backend deployer, and invoke the corresponding Python script through a selected absolute Python 3.13+ executable;
- forward arguments without silently resolving abbreviations; Python argparse uses `allow_abbrev=False`;
- support `--dry-run`, `--verbose`, `--non-interactive`, `--start`, `--no-restart`, and mutually exclusive `--enable`/`--disable` with the same meanings;
- support explicit `--config`, `--config-dir`, and checkout/root overrides for tests where implemented, with every step honoring the same selected file;
- fail nonzero with a concise actionable error and no secret values;
- never accept a secret on a command line.

Secret reset is an explicit `--reset-secret <kind>` operation. Optional backend flags must be documented rather than guessed. Validate the complete argument combination, selected checkout/config, resolved paths, and dry-run restrictions before any fetch, fast-forward, state write, or other mutation.

The following table applies to a long-running backend.

| Invocation | Active unit | Inactive or intentionally stopped unit |
| --- | --- | --- |
| No activation flag | Activate a changed desired release and retry owed activation; otherwise leave the healthy process running | Stage/validate the desired release but do not start it; retain an explicit pending-activation record |
| `--start` | Activate a changed desired release and retry owed activation; an intact already-active release is a no-op | Start the validated desired release and verify its health |
| `--no-restart` | Stage/validate without switching or restarting; keep the old real release running and retain pending reasons | Stage/validate without starting; retain pending activation |
| `--start --no-restart` | Usage error before mutation | Usage error before mutation |

Enablement is a separate durable desired state, not a side effect of staging, activation, or `--start`. With neither enable flag, preserve the actual enabled/disabled state; a first install defaults to disabled. For a daemon, `--start` controls the current process. For a one-shot job, apply its trigger policy. `--enable` or `--disable` records an explicit authorized boot-state transition and applies it only during the activation transaction; combined with `--no-restart`, it remains pending and no live enablement changes. `systemctl enable` is never an unconditional install/update step. Each outcome reports current and desired running/enabled states separately.

<!-- guard:oneshot-trigger-selection -->
**One-shot selection.** Track the installed job selection, the timer/path trigger’s armed (currently active) state, its enabled (boot) state, and the release’s business receipts independently. An inactive oneshot service between runs is normal. All rows perform zero customer operations from the installer. An independently due firing or a catch-up on arming is an authorized occurrence under its declared schedule.

| Invocation | Manual job | Timer or path job |
| --- | --- | --- |
| Changed selection with no activation flag | Stage until explicit selection consent via `--start` | For an armed trigger, select the new verified release and preserve the trigger. A disarmed trigger stays disarmed and the new selection is staged. |
| `--start` | Select the verified job for future manual invocation | Select the verified job, then start only the trigger if disarmed. Keep an already armed trigger running when only the job unit changes. |
| `--no-restart` | Stage only | Stage only, preserving selection, trigger and enablement |
| `--enable` or `--disable` | Reject before mutation | Set desired boot enablement only. Apply it on authorized selection or to an already selected trigger. While selection is deferred keep the transition pending. |
| `--start --no-restart` or `--enable --disable` | Reject before mutation | Reject before mutation |

Never start the one-shot business service to verify a deploy. If the trigger definition itself changes, reconcile its reviewed trigger policy and any due occurrence under the scheduler contract. An A invocation already in progress keeps its recorded A artifact and occurrence when B is selected. Its later receipt counts for A.

> **Caution — final review #5, N05 (unresolved):** when job and timer/path definitions change together, atomic replacement of each separate file does not prevent a cold boot between replacements from pairing A's trigger with B's launcher or vice versa. Require transition-compatible pairs or a versioned pair under one durable selection validated before dispatch. Preserve a mismatched wake-up for reconciliation and define quiescence, catch-up, and in-flight A receipts. Interrupt after the first replacement at a due occurrence in both cutover directions and verify actual effect and schedule version.
<!-- endguard:oneshot-trigger-selection -->

`--dry-run` may preview any accepted combination but performs no prompts, fetch/pull, package installation, writes, lock-file creation, account changes, migrations, topology changes, reloads, restarts, or side-effecting host probes. It reports the planned target, interpreter, files, and actions. Read-only local version/config/artifact inspection and an explicitly requested read-only remote query are allowed; it never re-execs. EOF or non-interactive mode never implies consent to start a service, mint a session, or install packages.

For long-running backends, a genuinely inactive update without `--start` and an active update with `--no-restart` may exit 0 only with a prominent `staged, not active` outcome and the resume command; neither is reported as healthy activation. Without `--no-restart`, an active service retries owed activation on rerun. An intentionally stopped service remains stopped until `--start` is explicit.

A no-op rerun means the requested target and desired state equal the intact last-healthy daemon state or verified one-shot installed selection and actual trigger state, all read-only artifact probes pass, no applicable owed action or requested enablement change remains, and actual config/credential generations match. After acquiring the existing lock, both install and update evaluate this branch **before creating a transaction or desired-state record**. It launches no install subprocess and makes no writes, prompts, fetch/fast-forward, `FETCH_HEAD`/fetch bookkeeping, migrations, topology changes, enablement changes, reloads, or restarts. Read-only local inspection and explicitly requested `git ls-remote`/remote query are permitted; if they resolve a different target, this is an update, not a no-op. Lock acquisition on the pre-created inode is not a managed-file write. Inspection and validation still occur and the branch exits 0.
For a selected one-shot with business evidence still outstanding, absence of a new receipt permits this no-write branch. Return its recorded first-install/update awaiting outcome. If a matching authorized receipt has appeared, reconcile that new evidence once without executing the job.

### Input and destination validation

Resolve and validate the complete secret-free inventory before prompts or mutation, using `instantiation`, `instantiation_validation`, and `host_validation` in [boilerplate.toml](boilerplate.toml). Evaluate the selected feature/mode predicates and `required_when` before substitution; require nonempty active values unless another `empty_meaning` is explicit. A disabled feature's entered values, defaults, credentials, commands, and paths remain dormant. Derived backend identifiers and listener/port are validated against existing host objects.

- Service descriptions are trimmed single-line printable values with no control characters or `%`; unsupported values are rejected rather than passed to systemd expansion.
- The reference host/relative path grammar is deliberately narrow: normalized `/`-separated segments match `[A-Za-z0-9._-]+`, exclude `.` and `..`, and contain no whitespace, percent, quote, backslash, or other destination grammar character. Reject paths with spaces or other unsupported characters early instead of rendering them incorrectly.
- Resolve every destination beneath its declared base and verify lexical plus symlink-aware containment. Reject root/self targets and collisions across units, config/secrets, releases, frontend roots, vendored trees, and nginx sites. Unit names and Python identifiers reject reserved words/names; an existing unmanaged host object requires explicit adoption, never implicit collision.
- Commands are TOML argv arrays, not strings to split or shells to evaluate. Record executable resolution, literal argv, working directory, effective deployer, and fixed non-secret environment. Build/install hooks run only in their staged release.
- Serialize each accepted value with the destination’s parser rules. In particular, construct systemd ExecStart as argv with systemd quoting, not shell concatenation; do not reuse one escaped string across INI, nginx, and systemd. Validation accepts only correctly parsed output or rejects before any write.

Validation fixtures MUST cover multiline descriptions, percent signs, whitespace-containing and nested paths, reserved Python/systemd identifiers, duplicate unit names, secret/config path aliases, and symlink/path escape attempts. In particular, assign the DB and broker kinds the same suffix and require failure before reading the existing credential, prompting, or writing anything. Compare complete normalized/canonical pathnames across every active kind and reject any unlisted alias; an intentional exception must have one explicitly registered logical credential with identical owner/readers/writer/generation/lifecycle.

## 3. Python 3.13+ bootstrap and virtualenv selection

### 3.1 Wrapper bootstrap

Before importing project/runtime Python modules, each wrapper MUST:

1. Discover every executable named `python3` or `python3.N` on `PATH`; do not use a fixed minor-version list.
2. Resolve/deduplicate candidate paths and probe actual versions without assuming `python3` is new enough.
3. Select an interpreter satisfying bootstrap floor 3.13 and exec the script through its absolute path.
4. Fail before host mutation if none qualifies, listing candidates/reasons and distro-neutral remediation.

The wrapper’s 3.13 bootstrap floor is the only allowed duplicate Python constraint. `requires-python = ">=3.13"` in `pyproject.toml` is authoritative for application and virtualenv selection. Provisioning code remains standard-library-only and compatible with bootstrap 3.13 even if a later project raises its application floor.

Never let an old distro Python fail first on `tomllib`, asyncio APIs, or project imports. Never invoke bare `python3` after selection.

### 3.2 Virtualenv and release selection

Each release manifest records source commit, `VERSION`, complete dependency-lock digest, local-wheel digest, Python implementation/full version/base-executable identity, and hashes of managed release files. `{{APP_VENV}}` is the operator-facing `current/.venv` path; the running unit instead contains the selected release’s resolved real path.

If the desired release already exists and read-only reconciliation proves its manifest, interpreter, installed distribution set, and managed-file hashes intact, reuse it without an install subprocess or managed-file write. Do not rebuild merely because a newer minor appeared. Damage or any identity mismatch requires a newly staged release; never repair an active virtualenv in place. If a damaged active release already occupies the canonical artifact-ID path, use a unique sibling directory named `<artifact-id>.repair-<transaction-id>` and render that real basename into the candidate unit; never overwrite or rename the directory beneath the running process. The stable artifact ID and unique release generation are both recorded.

When creation is required:

1. Read and validate the current floor and locked production resolution.
2. Rescan all candidates and probe actual versions.
3. Among satisfying candidates, test real venv capability (`venv` and `ensurepip`, with a temporary creation probe during a real run where necessary).
4. Choose the newest venv-capable candidate. A newer candidate lacking venv support must not block an older ready one.

> **Caution — final review #5, A18 (unresolved):** this ranking qualifies venv capability before proving the reviewed lock can install on the candidate. The newest venv-capable minor may have no compatible locked artifacts. Filter first by the complete Python constraint, environment markers, implementation/ABI, platform and wheel targets; rank only candidates with a viable reviewed resolution. Test two venv-capable minors where only the older has usable locked artifacts.
5. Record the absolute base path, implementation/full version, and interpreter artifact identity; print a prominent note when replacing an old/default interpreter.
6. Create a virtualenv inside the new staged release and install the exact hash-locked third-party/build set. Materialize and verify every selected contract into its dedicated owning-package vendor root before any build. Build with `<staged-venv>/bin/python -m pip wheel --no-build-isolation --no-deps --no-index --find-links <locked-wheelhouse> --wheel-dir <new-staged-wheel-dir> .`, then install the exact built wheel with `--no-deps --no-index` and no forced reinstall. Verify the realized backend and dynamic build requirements against the lock.
7. Build any selected contract-dependent frontend output, then verify the installed executable and packaged contract resources from a neutral working directory with checkout access removed. Only after every managed release file exists and passes read-only checks, seal the final file inventory/hashes into the release manifest and publish no bytes before that seal. A changed interpreter, dependency, contract, or frontend input produces a new artifact ID and activation debt.

Use the staged release’s absolute `.venv/bin/python` for dependencies, migrations, hooks, broker provisioning, and checks. Operator CLI examples may use `{{APP_VENV}}/bin/python` only after activation; rendered units and running processes use the immutable release path. No application code or hook mutates the currently active release.

If no candidate qualifies, fail before release or host mutation with all observed versions/capability failures. Automatically installing Python or a venv package requires explicit interactive consent; dry-run/non-interactive/EOF never grants it.

### 3.3 Durable update resolution and re-exec

Only update changes the control checkout. It acquires the pre-created backend deployment lock before fetch and pins one reviewed target commit for the whole transaction. Immediately after locking, read actual HEAD, desired/last-healthy state, owed actions, active references, credential generations, and enablement; resolve any requested target through local object inspection or read-only remote query. Return through the no-op branch before transaction creation when it applies. Otherwise:

1. Create the transaction and record the active/last-healthy artifact ID and target commit in an atomic, fsynced desired-state record before fast-forwarding the control checkout. The record includes the transaction ID and phase, not only a HEAD delta. No fetch or fetch bookkeeping occurs before this record.
2. Fetch and verify that the target is a reviewed fast-forward, then fast-forward only the deployer-owned control checkout. This never changes files visible to the running release.
3. Re-exec at most once per invocation for the pinned target, before host reconciliation, using `os.execv(sys.executable, ...)` so the pulled updater and provisioner are loaded. Preserve the deployment-lock descriptor and selected absolute interpreter across exec.
4. Record the attempt/phase and pass an internal per-invocation marker plus transaction ID. The child resumes the pinned target instead of fetching a newer one. An attempt record is not proof that exec succeeded: compare the running updater’s source identity with the target, and use only the current-invocation marker to suppress another attempt.
5. On every invocation, resume from desired state plus actual control HEAD, updater source identity, and last-healthy state. If HEAD is still the reviewed ancestor, complete the pinned fast-forward before re-exec; if HEAD already equals the target but the running updater is old, re-exec; then resume staging/activation. Thus a crash immediately before or after fast-forward/exec cannot lose the target when HEAD no longer advances or an earlier attempt was recorded.
6. On exec failure, leave desired state and the old active release intact, return nonzero, and report that the target remains pending. Never continue reconciliation with an old updater. A later invocation retries the recorded transition once; it must not lose the update merely because the checkout already contains the target.

Dry-run performs no fetch, fast-forward, state write, or re-exec. Every provisioner git command scopes `safe.directory` to this checkout on the command line; never set global `safe.directory=*`.

## 4. Ordered provisioning algorithm

### Install

1. **Read-only preflight:** parse typed selected values; validate feature/mode combinations, `required_when`/empty/format rules, derived identity and listener inventory, service kind/trigger, fixed checkout, bootstrap Python, tools, destination grammars, resolved path containment and uniqueness, selected config, current application/unit/nginx syntax, and interpreter/dependency viability. No mutation until all active noninteractive inputs and viable candidates are known and every disabled-feature input is dormant.
2. **Gather inputs and consent:** ask only applicable first-install config values and external secrets before creating a partial config. Obtain explicit consent separately for selected package installation, enable/start, and Telegram user-mode login. A static-no-build frontend grants no npm/install consent. Collect user-login inputs/consent now, but do not run the login helper before its virtualenv exists; bot-only mode collects its bot token without API ID/hash/session or user-login consent.
3. **Lock and revalidate inputs:** acquire the pre-created backend deployment lock before the first mutation and hold it through final state/health reconciliation. Re-read each prompted credential's canonical path, identity, generation, existence, and intended create/reset action; discard stale input or fail on generation mismatch without overwriting an intervening write. Acquire the host-wide nginx lock only for the serialized activation transaction below.
4. **Reconcile identity/directories:** use the privileged helper to create the distinct runtime principals and remaining protected directories with final owners/modes; bootstrap has already created the deployer and permanent lock. Verify runtime negative permissions as well as readability.
5. **Stage source/dependencies:** materialize the complete source at the pinned commit into a new release, select the interpreter, and install the hash-locked dependencies/build tooling. An intact identical sealed release is reused without an install subprocess.
6. **Resolve contracts:** before any wheel or contract-generated frontend build, validate compatibility and vendor canonical artifacts into the owning package's dedicated staged vendor root idempotently. Reject non-descendants, escaping/absolute/symlink/colliding targets before any removal/copy.
7. **Build and seal artifacts:** build/install the local wheel through the locked offline command, build the selected bundled frontend, and validate the selected static output without invoking unselected commands. Verify the installed executable and contract resources from a neutral directory with checkout access removed, then seal the final managed-file inventory/hashes. No source checkout import can substitute for installed-wheel verification.
8. **Stage non-session config and credentials.** Parse the versioned INI and stage prompted/generated credential candidates in deployer-only transaction state. Leave the activation ID unresolved until all runtime credential generations are final. Preserve existing boot selections throughout.
9. **Mint selected sessions:** only when `telegram.mode=user` and no valid staged/active session exists, run the login helper as the backend deployer using the staged virtualenv and prepared API inputs. Validate authorization before committing the staged session generation. Cancellation/failure removes only temporary login artifacts, preserves any prior valid credential, aborts activation, and leaves an explicit retryable state and rerun command. Bot-only mode validates its externally issued bot token through the real HTTP Bot API adapter and performs no interactive user minting.
10. **Finalize identity and validate staged content.** After step 9, freeze the release/config and every runtime credential generation, derive the activation ID, and render the final literal tuple into non-authoritative unit/socket/trigger/nginx previews. The root helper checks the typed policy inputs and verifies final-named unit candidates with their dependencies and drop-ins. As the deployer, run the sealed application’s read-only `--check` using the protected staged config and secret paths. Verify the candidate inventory and intended modes. Record final runtime-path validation as outstanding.
11. **Post-provision:** before external mutation, verify immutable migration history/checksums, compatible schema ranges, and the last safe code rollback point. Run migrations as the deployer through the staged virtualenv under the database-scoped lock with the transactional ledger protocol. A failure aborts before broker or activation and leaves the old release untouched; a later failure after committed expansion follows the schema-coexistence recovery below.
12. **Broker:** when enabled, declare application-owned exchanges/queues/bindings with the service’s own credential and bounded calls.
13. **Finish staging.** Verify sealed release identity, staged bytes and complete candidate inventory. Persist the applicable activation/reload reasons, including `final_runtime_validation`, before their actions. A deferred selection stops here with `staged, not active`. Keep staged secrets owner-only and leave published generations, unit/trigger selection, enablement and loaded nginx unchanged.
14. **Activate.** Under the relevant locks publish the complete immutable generation unselected and run the typed `validate-final-runtime` operation against it. Failure preserves the prior selection or prior absence, canonical records, enablement and pending debt. On success the helper may reconcile canonical operator records, install the eligible unit and trigger/socket, then `daemon-reload`. Apply authorized enablement and trigger/service actions from section 2. Switch `current` and selected frontend/nginx artifacts only in the authorized activation. Verify the actual daemon and promote its health evidence, or record the verified one-shot installation and its own receipt status under section 9. EOF never grants enable/start consent.

### Update

1. Perform read-only flag/checkout/config/artifact preflight, acquire the existing backend deployment lock, evaluate no-op before transaction creation, then resolve/persist the pinned target and fast-forward/re-exec as above. Dry-run returns before any of these mutations.
2. Resume the durable transaction even if HEAD did not advance on this invocation. Reconcile the same idempotent ordered steps without re-prompting existing config/nonempty secrets. Re-read credential identity/generation/action after every lock reacquisition and before any staged write.
3. Merge new INI keys into a versioned non-active candidate without changing canonical operator values or live boot selections. Resolve contracts before building, stage and seal a complete release/environment, commit every staged runtime credential generation including any required minted/replaced session, then finalize the activation ID/tuple and repeat staged-content validation. Detect changes from source, `VERSION`, lock/local-wheel, interpreter, config, contract, unit/socket, credential generations, and frontend artifact identities—not from HEAD alone. Never modify the active release, virtualenv, published activation generations, canonical operator records, or enablement during staging.
4. Record the schema target/checksums and compatibility/rollback boundary, then run the locked, ledger-compatible migration protocol before broker topology or activation. Preserve every prior and new pending reason across failures and reruns.
5. Validate all required application and typed unit/socket/nginx candidates before publishing an activation generation or changing any live boot selection, `current`, enablement, restarting, or reloading. A required nginx change blocked by drift/validation aborts coupled actions. A deferred update ends staged with old boot-visible and externally restartable release/config/credential generation unchanged.
6. Use install step 14 for the pinned selection, including after an interrupted update. Reconcile any published but unselected candidate under lock and revalidate the exact final tuple before changing canonical records or selecting it. A daemon requires the intended live instance and generations. A one-shot can finish as `updated, awaiting first run` after its installation and trigger checks, independently of its prior release’s evidence. Deployment does not dispatch a customer operation to obtain a receipt.

Schema reconciliation MUST precede broker/network topology work and activation. Migrations must support the old and candidate releases throughout their coexistence and code-rollback window; an incompatible change requires an explicit stop/maintenance plan instead of pretending that deferred restart provides compatibility.

### Schema coexistence and the code-rollback boundary

The normal online path is **expand → deploy/activate → observe → contract in a later release**. Historical data backfills remain separate as specified in [DATABASE-SETUP.md](DATABASE-SETUP.md).

1. Every staged release manifest declares its inclusive compatible schema-version range. The update records the current schema version, ordered target versions and checksums, candidate range, active/last-healthy ranges, and the **last safe code rollback artifact ID** in desired state before the first migration can mutate the database.
2. For each expand migration through the target, prove that the old running release and every release still eligible for rollback support the resulting schema as well as the candidate. Additive nullable columns/new tables and compatible new reads/writes are examples, not blanket approval; inspect actual old queries, constraints, triggers, and write shapes on real PostgreSQL. Old and candidate code must both keep reading and writing correctly after the migration and after any later deploy step fails.
3. Activate only after every coupled broker/config/unit/nginx candidate succeeds. If a later step fails, do not roll back committed schema or claim that preventing restart restored compatibility. Keep or restore the compatible old real release and its prior coupled artifacts, retain activation debt, and verify old-version reads and writes against the expanded schema. The recorded last safe code rollback point must still support that schema.
4. Only after no old release needs the pre-contract schema, required backfills/observation are complete, and the rollback floor has advanced past those releases may a later release remove old columns/tables or tighten constraints. Contract migrations update the compatible ranges and last safe code rollback point before activation. Rolling back below that floor is forbidden even if the code artifact still exists.
5. An incompatible change cannot use the online path. Require an explicitly authorized maintenance window, stopped old and candidate writers/readers as applicable, drained durable writes, backup and tested restore, bounded execution, and a recovery procedure that does not accept new writes into an abandoned timeline. Activation occurs only after the stopped maintenance plan and compatible host artifacts succeed; failure follows that plan rather than exposing an unsupported old process indefinitely.

A database restore is a disaster-recovery action, not an ordinary code rollback after new writes may have arrived. Migration serialization, transactional ledgers, checksums, and nontransactional recovery follow [DATABASE-SETUP.md](DATABASE-SETUP.md); deployment state references those identities but never replaces the database's authoritative ledger.

## 5. Prompts and secret writes

Required config questions are asked only on first creation. Write the INI once after all answers, preserving template comments. A blank prompted value is not silently converted into a configured empty answer unless explicitly allowed.

Secrets follow [SECURITY.md](SECURITY.md):

- External DB/broker/provider/API credentials are prompted, never generated.
- Service-owned signing keys may be CSPRNG-generated.
- Interactive delegated sessions may be minted.
- Echo-off input is confirmed and bounded; missing non-interactive values fail.
- Nonempty files are never re-prompted/read back for display/overwritten; empty files count as missing.
- Reset obtains/validates the replacement before discarding the old value.
- Temp file is same-filesystem, no-follow, owner-only from creation; owner/mode are set before atomic replace. Symlink destinations are rejected.

Secret values never enter process arguments, logs, unit files, environment overrides, or shell history.

Prompted/generated/minted values are written as versioned, owner-only generation candidates in protected transaction state. Their canonical operator paths are lifecycle records, not boot sources. Only the selected activation transaction has the helper publish the exact approved staged bytes into a complete root-owned activation generation with final owner/group/mode, validate it as the runtime at its final paths, then select it through the unit; `--no-restart`, inactive staging, validation, and dry-run change neither live selection nor canonical records. The active generation record and unit file identity change only after the complete config/credential generation exists, and rollback selects the retained prior generation only when its external validity permits.

### Credential rotation and activation recovery

Use the per-credential registry in [SECURITY.md](SECURITY.md) before `--reset-secret` or an externally initiated rotation. Resolve the complete generated pathname inventory and reject aliases before reading an existing secret or prompting for a replacement. The registry selects the consumer/restart owner, reload exception if any, fresh authenticated proof, and externally owned old-credential outcome for every enabled kind. PostgreSQL runtime and migration passwords follow the single-verifier cutover below wherever it differs from the generic overlap/revocation sequence.

1. **Stage and validate the replacement.** Obtain it through the protected prompt or selected minting flow, write only a versioned transaction candidate, and validate a bounded fresh connection as the permitted identity where the external service supports that probe. Preserve the current active value until replacement validation and explicit activation; a deferred rotation leaves it untouched. Where overlap is supported, retain any previous-value recovery copy only as a unique owner-only `0600` transaction artifact; never print or place either value in argv/logs.
2. **Persist non-secret rotation intent before replacement.** Record the canonical credential ID/path, new generation, consumer/unit, activation method, transaction/phase, verification requirement, and pending external-revocation outcome in desired/pending state. The writer's generation change is an activation trigger independent of config/source diffs. No secret bytes or digest enter these records.
3. **Commit and activate.** Only in the selected activation transaction, have the helper publish a complete new activation generation containing the exact staged credential and compatible release/config, pass final-path validation under the runtime identity, reconcile the canonical operator record, and install the unit selecting those literal paths. Perform the registry's restart or explicitly supported reload only after that selection exists. Close every old pool/client. Verify the intended new PID/invocation/artifact/activation/config/credential generations and make a fresh authenticated connection or operation as the intended runtime using the replacement. A separate deployer probe, local file read, `--check`, or process existence is not completion. Migration-only credentials instead prove their next deploy-only connection and cause no unrelated runtime restart.
4. **Preserve failure and rerun safely.** If activation or fresh authentication fails, retain the generation, desired credential reference, and activation debt. Retain the old activation directory and live unit selection; restore the prior canonical operator record only when its external credential remains valid and that recovery is selected, otherwise follow the declared revoke-first interruption procedure. Canonical reconciliation alone never changes a running/booting process. A rerun reconciles actual file generations, unit-selected activation, running clients, and external state before retrying, without re-prompting for an intact replacement or clearing debt from a local probe. A restored old operator record must not be mislabeled as the activated new generation.
5. **Finish external revocation separately where the mechanism has a distinct revocation step.** Only after the intended consumer is healthy with the replacement does the authorized external administrator perform the agreed old-password/token/session revocation. Record its confirmed outcome or retain `awaiting_external_revocation`/`unknown_external_state`; neither a successful local write nor a healthy new connection proves revocation. That owed external step prevents a no-op/complete result even when the service itself is healthy. PostgreSQL's single-verifier cutover instead records the password change itself as revocation for new connections and leaves no additional old-password revocation debt.

> **Cautions — final review #5, R1-35/N03/N08 (unresolved):**
> - **RabbitMQ internal user:** this generic later-revocation step does not model its single password verifier. Record the authentication backend; for internal users, coordinate the administrator's password replacement, fresh old/new login evidence, closure/reconciliation of existing channels, durable backlog and explicit activation-failure recovery. Do not wait for a fictitious second password change. Test with an open pre-cutover connection.
> - **Native bearer:** rollback to the retained old generation can restore a locally compared retired token regardless of issuer records. Select old compatible code with current eligible material under a rollback-independent retirement floor, use a defined fresh issuer authority, or block rollback. A must remain denied after A→B rotation and subsequent rollback; declare established-connection deadlines.

### PostgreSQL single-verifier cutover

PostgreSQL stores one current password verifier per LOGIN role. Changing it is the external revocation event for new connections; the old and new passwords never overlap. Existing pooled connections can mask that fact and must all be closed before proof. Use this authorized runbook for both application and separate migration passwords:

1. **Stage without requiring overlap.** Obtain the proposed replacement through the protected prompt and write an owner-only generation candidate. Do not require a fresh new-password connection before the role is changed. Preserve the active generation and old external password until the authorized cutover. Persist the non-secret credential/generation, consumer, transaction, maintenance and recovery intent before the external change.
2. **Quiesce and close.** Under the declared maintenance policy stop or drain new DB work and close every old runtime/deployer pool and client. A still-open old connection is not evidence that a future reconnect or rollback will work. Migration-only rotation closes deployer clients without causing an unrelated runtime restart.
3. **Change the external verifier.** The authorized database administrator uses interactive `psql \password` for the selected role; the installer never uses administrator credentials. Record `external_password_changed` with the exact role/generation and bounded confirmation. From this commit the old password must fail new connections; no separate post-activation old-password revocation remains owed.
4. **Activate and prove fresh use.** Publish the complete new generation unselected, pass `validate-final-runtime`, reconcile canonical records and install the new unit before restarting the intended backend. Create a new pool and perform a bounded real query as the runtime with the replacement. For a migration-only credential, instead open a fresh staged-release connection as the deployer and perform the intended migration/ledger check. Local file reads, an old pool or `--check` alone cannot clear the debt.
5. **Recover without assuming old validity.** If activation or fresh authentication fails, retain `external_password_changed` and verification debt. Explicitly select either administrator restoration of the previous password plus a compatible old activation, or retention of the new password while repairing/retrying the candidate. Close all pools again before either proof. Reconcile actual role access and generation state on rerun, record `unknown_external_state` when necessary, and never claim simultaneous old/new validity or roll back to a credential that no longer works.

A separately designed dual-role rotation requires a new recorded decision covering login identity, grants, connection routing and rollback; it is not part of this reference runbook.

<!-- guard:deployment-signed-key-retirement -->
### Signed-session key retirement and rollback

When `browser_ui.session_mode=signed`, the root helper also owns a monotonic key-retirement ledger outside activation generations. Follow [SECURITY.md](SECURITY.md#rollback-monotonic-signed-key-retirement) for its authority and runtime enforcement. Before retiring a `kid`, activate and prove a ledger-capable release with a currently allowed signing key and record the session-auth rollback floor. Commit retirement under the ledger lock with compare-and-swap/high-water checks, fsync and atomic replacement; ordinary activation rollback cannot rewrite it. A rollback target must enforce the ledger and select an activation containing an allowed key, otherwise block rollback or fail signed authentication closed. Restoration takes the maximum valid retirement high-water before intake. The ledger is not part of the activation ID.

> **Caution — final review #5, N07 (unresolved):** maximum available high-water does not make an absent retirement recoverable. A complete restore can also rewind SID revocation and account `auth_epoch`. Do not open intake solely because restored files agree. Require independent current authority/revocation evidence, or use the unknown-freshness policy in [SECURITY.md](SECURITY.md) to block intake and invalidate/rotate safely. Test pre-logout restoration and a pre-retirement ledger with no newer trusted copy, separately for opaque and signed modes.
<!-- endguard:deployment-signed-key-retirement -->

Rotation and revocation may require a separately authorized external operation; install/update never acquires DB/broker administrator credentials to perform it. Compromise response that revokes first explicitly accepts loss of the old running connection and follows its interruption/runbook decision rather than claiming seamless recovery.

## 6. Live INI merge algorithm

Update merges keys, never values:

1. Read bytes without normalizing line endings. Reject decode/parse failure or symlink by leaving live untouched and writing a non-active `.ini.new` candidate in the unique transaction state directory with a warning; never require the deployer to write into the shared config directory.
2. Parse with `configparser(interpolation=None)` and scan sections/options using parser-compatible rules, including `[DEFAULT]`, `key: value`, multiline indentation, and case-sensitive sections.
3. Add each missing template key with its complete comment block in template order.
4. Skip and report additions that would override an inherited `[DEFAULT]` value, reactivate a deliberately commented-out key, turn a blank prompt-only key into an explicit empty value, or lack a safe source line.
5. For live-only keys, reconcile one `# [update] not in config.example.ini` marker. Never delete/comment out the key. Remove stale tool-generated markers when a key returns to the template.
6. Re-parse proposed bytes and compare against pre-merge resolved values: every old value must remain identical; nothing may disappear; only requested additions may appear.
7. On any mismatch, leave live untouched and emit `.new` in the unique transaction state directory. On success, seal a versioned non-active config candidate with the recorded owner/mode and original line-ending style. Never overwrite another transaction’s backup or publish the candidate during staging.
8. A real addition records config activation debt in desired state before any publication; annotation-only reconciliation does not. Only the activation transaction preserves the exact prior canonical bytes in a unique backup, publishes a complete new activation generation containing the approved INI, passes final-path validation as the runtime, and reconciles the canonical operator config before installing the unit that selects the new generation. A deferred update leaves canonical bytes, live unit selection, and every boot generation unchanged.

Fresh INI writes and merges use the same parser gate and atomic no-follow writer, but fresh/update candidates live in protected transaction state until activation. Invalid application config blocks activation even with `--start`; leave the running process on its unit-selected config, credentials, and immutable release, with pending debt intact. At boot or an externally initiated restart before unit replacement, the old real-path unit MUST still select the old activation config and credential generation even if canonical operator files were already reconciled.

## 7. Host filesystem requirements

| Path/object | Owner:group | Mode | Notes |
| --- | --- | --- | --- |
| `{{CONFIG_DIR}}` | `root:root` | `0755` | Protected shared parent; never systemd ConfigurationDirectory |
| Live backend INI | `{{APP_DEPLOY_OS_USER}}:{{APP_OS_GROUP}}` | `0644` | Canonical operator/lifecycle record only; no secrets and never a running-process boot input |
| INI/unit/nginx backups and candidates | `{{APP_DEPLOY_OS_USER}}:{{APP_DEPLOY_OS_GROUP}}` | `0600` | Unique per transaction in protected deployment state |
| Canonical operator credential files | `{{APP_DEPLOY_OS_USER}}:{{APP_OS_GROUP}}` | `0640` | Lifecycle records only; the runtime reads its immutable activation copies instead |
| Migration DB password | `{{APP_DEPLOY_OS_USER}}:{{APP_DEPLOY_OS_GROUP}}` | `0600` | Never group/world readable; absent from the runtime profile |
| Selected browser credential store and its lock | `root:{{APP_OS_GROUP}}` / `root:root` | `0640` / `0600` | Root CLI alone writes; backend reads hashes/grants only |
| Signing-key retirement ledger and lock | Ledger `root:{{APP_OS_GROUP}}`; lock `root:root` | Ledger `0640`; lock `0600` | Signed sessions only; outside activation generations; root helper alone advances monotonic non-secret retirement state, runtime reads fresh |
| Control checkout including `.git` and update entry points | `{{APP_DEPLOY_OS_USER}}:{{APP_DEPLOY_OS_GROUP}}` | `0700` dirs, owner-only files | No runtime/root execution of checkout code; root uses only helper |
| Deployment-state directory | `{{APP_DEPLOY_OS_USER}}:{{APP_OS_GROUP}}` | `0750` | Protected ancestors; runtime has no write; release traversal only |
| Desired/installed/last-healthy state, pending actions, baselines, lock files | `{{APP_DEPLOY_OS_USER}}:{{APP_DEPLOY_OS_GROUP}}` | `0600` | Atomic state records; lock inodes are never replaced |
| Versioned releases, virtualenvs, vendored artifacts | `{{APP_DEPLOY_OS_USER}}:{{APP_OS_GROUP}}` | `0750` dirs, `0640` files, `0750` executables | Complete immutable-to-runtime artifacts; no secrets |
| Published activation generations | `root:{{APP_OS_GROUP}}` | `0750` dirs, `0644` INI, `0640` runtime secrets | Complete immutable config/credential generation beneath `{{CONFIG_DIR}}/activations/<activation-id>`; published before and literally named by the unit |
| `{{APP_DATA_DIR}}` | Backend runtime identity | `0750` | Runtime-writable persistent data; no deployment records here |
| `{{PROTECTED_DOWNLOAD_DIR}}`, only when selected | Backend runtime:root-policy-selected nginx worker group | `2750` setgid directories, `0640` files | Dedicated `/var/lib/<service>-downloads` sibling outside private data/deployment state; backend writes, nginx reads, every nested directory inherits the nginx group, no other group access |
| Pending activation | `{{APP_DEPLOY_OS_USER}}:{{APP_DEPLOY_OS_GROUP}}` | `0600` | Under deployment state, never under runtime data |
| Pending nginx reload | `{{APP_DEPLOY_OS_USER}}:{{APP_DEPLOY_OS_GROUP}}` | `0600` | Managed public site only; under deployment state |
| Local status socket via companion systemd socket unit | `{{APP_OS_USER}}:{{APP_DEPLOY_OS_GROUP}}` | `0660` socket | `/run/{{SERVICE_NAME}}-status.sock`; systemd creates/chowns the socket, backend accepts its inherited FD, backend deployer connects, unrelated accounts are denied |
| Optional private logs | Backend runtime identity | `0700` dir, `0600` files | Journald remains normal logging |
| Managed unit | `root:root` | `0644` | Validated atomic artifact installed by helper |
| Managed nginx site | `root:root` | `0644` | Runtime and deployer cannot modify live file directly |
| Published browser static releases | `root:root` or `{{APP_DEPLOY_OS_USER}}` | `0755` dirs, `0644` files | Only when `browser_ui`; nginx-readable; no secrets; runtime cannot write |

The backend default `StateDirectory` path and resolved data directory are one object, with systemd alone reconciling its runtime owner/mode; do not also create it through the helper. A custom data-path override is owned solely by the helper and removes StateDirectory as specified in section 8. The companion status socket likewise has only its systemd socket-unit owner. Inspect actual state-directory owner/group/mode and socket owner/group/mode after first start and restart, including the custom path, rather than validating only unit text.

Check every ancestor for ownership, absence of runtime/deployment-group write where prohibited, and traversal/readability as the actual backend/nginx identity. A file mode alone is insufficient: test modification, rename, removal, and replacement under the real runtime account both with and without the unit sandbox. Externally managed certificate path accessibility is a host prerequisite, not an application runtime retry loop.

## 8. Canonical systemd unit

The instantiated long-running service template MUST contain no unresolved placeholders and at least the following shape:

```ini
[Unit]
Description={{SERVICE_DESCRIPTION}}
After=network-online.target {{SERVICE_NAME}}-status.socket
Wants=network-online.target
Requires={{SERVICE_NAME}}-status.socket
StartLimitIntervalSec=60
StartLimitBurst=4

[Service]
Type=simple
User={{APP_OS_USER}}
Group={{APP_OS_GROUP}}
WorkingDirectory={{APP_DEPLOY_STATE_DIR}}/releases/<artifact-id>
ExecStart={{APP_DEPLOY_STATE_DIR}}/releases/<artifact-id>/.venv/bin/python -m {{PACKAGE_NAME}} --config {{CONFIG_DIR}}/activations/<activation-id>/{{SERVICE_NAME}}.ini --secret-dir {{CONFIG_DIR}}/activations/<activation-id>/secrets
Restart=on-failure
RestartSec=3
RestartPreventExitStatus=78
TimeoutStopSec=30
StateDirectory={{SERVICE_NAME}}
StateDirectoryMode=0750
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths={{APP_DATA_DIR}}

[Install]
WantedBy=multi-user.target
```

Every long-running unit has a companion `{{SERVICE_NAME}}-status.socket` owned and rendered through the same root policy. It is not independently enabled and contains:

```ini
[Unit]
StopWhenUnneeded=yes

[Socket]
ListenStream=/run/{{SERVICE_NAME}}-status.sock
Service={{APP_UNIT_NAME}}
FileDescriptorName=status
SocketUser={{APP_OS_USER}}
SocketGroup={{APP_DEPLOY_OS_GROUP}}
SocketMode=0660
```

The socket is a direct child of root-owned `/run`, so no runtime-group directory traversal is required. `StopWhenUnneeded=yes` and the service's `Requires`/`After` relationship tear the socket down with an intentionally stopped service. The `--status` client first verifies an existing active MainPID and refuses to connect when the intended service is inactive, so its probe never requests socket activation of a new application. Deployment repeats that state check around the bounded call and treats an invocation/artifact change as failure.

A `service_kind=one_shot` renders `Type=oneshot`, `Restart=no`, literal launcher argv and no status socket. Select manual invocation or an explicit `.timer`/`.path` trigger. Apply the trigger-specific flag table in section 2. Timer argv names the schedule. The launcher uses the versioned calendar and durable cursor to reserve the nominal UTC occurrence before dispatch. It records each due, coalesced or skipped occurrence and creates a new attempt for recovery under the original effect identity. Manual and path identity, clock boundaries and catch-up follow [CONTRACTS.md](CONTRACTS.md). Apply the installed-selection and receipt rules in section 9.

Rules:

- Replace every `<artifact-id>` and `<activation-id>` with the validated real release basename and complete config/credential generation identity before candidate validation. Never leave `current`, a canonical operator path, or another mutable symlink in WorkingDirectory/ExecStart, including `--config` and `--secret-dir`. The `current` link and canonical INI/credentials are for operators only.
- A long-running reference service is `Type=simple`. Render `Type=notify` only when that exact build actually sends readiness through the notify protocol; add `WatchdogSec` only with real watchdog notifications. Neither an active systemd state nor a readiness notification replaces the running-instance status/artifact verification below. The application accepts exactly one inherited socket named `status` through `LISTEN_FDS`/`LISTEN_FDNAMES`, serves the existing process on it, and never binds, chmods, or chowns another status socket. A one-shot has no companion status socket.
- Render `StateDirectoryMode=0750` explicitly wherever systemd manages the state path. Never rely on the service manager's default directory modes. The backend runtime identity does not belong to the deployment group.
- With the default derived data directory, `StateDirectory={{SERVICE_NAME}}` resolves to exactly `{{APP_DATA_DIR}}` under `/var/lib`. systemd is the sole creator/mode reconciler for that state path. The privileged helper does not separately create, chmod, or declare the same object. Verify actual owner/group/mode and socket ownership/access after first start and every restart; a staged/inactive backend cannot claim those live checks.
- An advanced custom backend data path outside its default instead omits both `StateDirectory` and `StateDirectoryMode`; do not put an absolute custom path in StateDirectory or leave an unused default state directory managed alongside it. The privileged helper creates/reconciles exactly the resolved custom path as the backend runtime identity with mode `0750`, validates its ancestors and negative permissions, and retains only that path in `ReadWritePaths`. Reinspect it after first start/restart. No path is defined by two competing owners. Any custom-path helper reconciliation runs before starting/restarting the unit; after start, systemd retains the selected runtime paths and the helper never fights it by resetting the default path again.
<!-- guard:deployment-protected-download-rule -->
- When `protected_downloads` is selected, the helper creates/reconciles exactly `{{PROTECTED_DOWNLOAD_DIR}}` as backend-runtime:root-policy nginx group with setgid `2750` directories and `0640` files, and adds only that root to `ReadWritePaths`. The backend preserves setgid `2750` and the inherited nginx group on every nested directory it creates (or uses an explicitly equivalent tested default ACL); its temporary files are created in the final destination directory, set to `0640`, and atomically renamed there. Validate every ancestor and actual read/traverse as the nginx worker on backend-created and replaced artifacts, not only helper-created fixtures. nginx receives no traversal or read grant to the backend private data directory, deployment state, or unrelated trees.
<!-- endguard:deployment-protected-download-rule -->
- The installer performs `--check` before activation. The main process itself parses the same config and exits `EX_CONFIG` (78) on permanent config failure; `RestartPreventExitStatus=78` applies to that main process. Do not rely on a failing `ExecStartPre` to suppress `Restart=on-failure`.
- `TimeoutStopSec` exceeds the summed bounded runtime shutdown budget {{SHUTDOWN_TIMEOUT_SECONDS}} plus margin. Stop intake/WS/broker, drain, and close dependencies within it.
- Add `LogsDirectory`/`LogsDirectoryMode=0700` only for protected file output. Optional ReadWritePaths use supported optional-path syntax so a missing optional directory does not prevent mount-namespace setup.
- Do not use `ConfigurationDirectory=` for the shared root-owned config directory.
- Do not put secrets in `Environment=`, unit text, or Exec arguments. `PYTHONPATH` is allowed only for deliberate import-light shared source paths.
- Root/capability exceptions require a recorded reason and minimum rights. Internet-facing subprocesses should not inherit control-agent privileges.

### Unit validation and live drift

1. In staging check the declared User/Group, real release and data paths, literal final activation arguments and unit policy. Exercise the package and config against staged paths as the deployer. Reserve actual runtime traversal, reads and negative-write checks for the published unselected generation via `validate-final-runtime`. Reject canonical operator paths and mutable activation symlinks in boot arguments.
2. Stage outside `/etc/systemd/system` and every active include path under `{{APP_DEPLOY_STATE_DIR}}/candidates/<transaction-id>/`. Keep the service’s final `.service` basename and the final basename of each applicable companion. A long-running service has its status socket. A timer/path job has its selected `.timer` or `.path` trigger. A manual job has no companion; never pass a `*.new` file directly to the verifier.
3. Build a private verification unit search root containing all final-named candidates for the selected service kind, intended drop-ins, and intended dependency units. Run the target host’s `systemd-analyze verify` against this root/units with dependency errors enabled using its supported options and require zero unknown-setting warnings. If the target cannot faithfully validate the candidates with drop-ins, dependencies and applicable socket or trigger linkage, report verification as unavailable and block installation rather than accepting a basename-only or mocked check.
4. Keep deployer-only last-installed and last-healthy baselines/hashes in deployment state. Identical live/root-rendered preview is a no-op only after actual content and owed-action checks. If live matches baseline, an updated typed request is eligible for later activation. If live was directly edited, preserve it and emit a non-active preview; require manual reconciliation.
5. Host customizations belong in `/etc/systemd/system/{{APP_UNIT_NAME}}.d/*.conf`; the installer never deletes overrides and validation includes both intended and preserved live drop-ins.
6. Staging installs no live service, socket or trigger. Only after `validate-final-runtime` passes during activation, preserve a unique transaction backup and have the helper independently render and atomically install the eligible root-owned `0644` service and applicable companion-unit bytes from the approved typed snapshot. Compare its digest with the validated preview and reject any difference; run `daemon-reload` only after valid active change. Validation failure or deferral leaves the prior units and real release active and records pending work.

## 9. Durable activation state, debt, and locking

Activation triggers include source/version, dependency lock or local wheel, virtualenv interpreter, real-path unit, substantive config, schema, vendored contract, every changed credential generation according to its registry action, and required topology changes. A credential replacement creates debt even when no config diff exists; migration-only credentials use their next deploy-only connection instead of causing an unrelated restart. Comment-only config markers do not trigger activation. `--no-restart` defers; `--start` selects an inactive service only after all validation passes.

The deployer-owned state directory contains:

- `desired.json`: pinned source commit and derived artifact ID, activation ID and literal config/secret-directory paths once credential finalization completes, transaction ID, phase, requested one-shot trigger/enablement intent where applicable, config/unit/nginx/frontend identities, unioned activation reasons, non-secret credential generation/consumer/activation/verification records and external-revocation outcomes, and—when database migrations are selected—the current/target schema versions and checksums, compatible ranges for active/candidate releases, and last safe code rollback artifact ID, plus session-auth rollback floor and observed retirement high-water when signed sessions are selected;
- `last-healthy.json`: for a daemon, the last verified real release directory and artifact ID, activation ID and exact generation paths, verified unit invocation/process instance IDs, activated config/non-secret credential generations, compatible unit/config/nginx baselines, frontend asset compatibility window/catalog identity, and compatible schema range/rollback floor; the database ledger remains authoritative for applied migrations;
- `installed.json` for a one-shot, written atomically under the deployment lock: the verified selected artifact/activation and generation paths, final runtime-check evidence, unit/trigger identity, actual armed and enabled states where applicable, selection transaction, and whether it was an install or update. It is deployer-owned `0600` bookkeeping. The unit remains the boot authority. Keep per-selection invocation references in `last-healthy.json` keyed by executing artifact/activation. The job’s receipt store remains authoritative for business outcomes.
- `{{PENDING_RESTART_FILE}}`: non-secret reasons, credential IDs/generations where applicable, and owning transaction IDs;
<!-- guard:deployment-pending-reload-state -->
- `{{PENDING_RELOAD_FILE}}`: the backend's non-secret nginx reasons and owning transaction IDs;
<!-- endguard:deployment-pending-reload-state -->
- unique per-transaction backups/candidates and never-replaced lock files.

For a one-shot, compare desired state with verified on-host selection and trigger state. Write `installed.json` only after final-path validation and selection/trigger checks pass. If interrupted before that write, resume the existing selection transaction. Reconcile its verified final tuple with the on-disk and manager-loaded service/trigger definitions and actual trigger state. Complete only outstanding actions and preserve the transaction’s original install/update classification. A first selected installation with no corresponding receipt reports exactly `installed, awaiting first run`. A selected update with no receipt for its own activation reports exactly `updated, awaiting first run`, even if A has successful receipts. Record `awaiting_first_run` as a business evidence obligation for that selection. An unchanged rerun with no new evidence returns the same message with zero managed writes, restarts or business calls. When an authorized occurrence completes, match its occurrence/request, artifact/activation and attempt to its exit/result receipt. Preserve earlier releases’ evidence and record the actual new outcome, including failure. A receipt mismatch never proves success for the selected job.

Write and fsync desired state and pending reasons before the corresponding actions. Under the relevant locks clear only reasons proved satisfied. A long-running backend requires the complete verification below before promotion. A one-shot’s installed selection can clear installation debt while its business evidence is outstanding. Promote operational evidence only for a matching successful invocation. A credential rotation that requires fresh authenticated use keeps its own outstanding evidence until such use is observed. Track external revocation separately. Neither credential obligation implicitly authorizes running a customer job.

### Backend activation verification

For the long-running backend with owed activation work, perform this sequence before clearing any reason:

1. Resolve `{{APP_UNIT_NAME}}` and its verified real-path `ExecStart` release plus literal activation config/secret directory. Inspect its active/sub state, MainPID, invocation ID, and actual start time; a leftover process, failed invocation, or unit running another release/activation is not success.
2. As the backend deployer, invoke the socket-only `--status` contract from [CONTRACTS.md](CONTRACTS.md) against the running instance's local status socket; it needs no generation secret access. Require bounded success, `live=true`, `ready=true`, the expected service/artifact/activation/config/credential generations, and a PID/instance matching the intended systemd invocation. Record the verified instance only after these checks.
<!-- guard:deployment-http-activation-verification -->
3. When HTTP is enabled, additionally query `/health` directly on {{BACKEND_BIND_HOST}}:{{BACKEND_PORT}}, not through public nginx. Require HTTP 200 and valid JSON with `status="ok"`, the exact expected service/artifact/instance, and no degraded check. HTTP 503, a 200 response containing `"degraded"`, wrong/missing identity, invalid JSON, or timeout all fail. Query `/version` on the same listener and require identical service/artifact/instance to its startup snapshot. Public nginx success is additional evidence only and cannot clear direct-backend debt.
<!-- endguard:deployment-http-activation-verification -->

A long-running headless backend uses the same local status/PID/artifact checks without HTTP. For one-shots use the separate installed-selection and receipt procedure above. The verifier reads authorized evidence without replaying the customer operation. Any explicitly authorized synthetic canary has its own synthetic occurrence and receipt.

Any mismatch retains activation debt and desired state. Recovery verifies the compatible old artifact and instance through the same procedure before declaring rollback healthy. `curl --fail`, HTTP 200, systemd `active`, or a process matching only a package name is never the complete activation gate.

For daemon activation or post-activation health failure, keep the debt and desired record. If a compatible last-healthy release exists, restore its real-path unit selecting the retained exact activation generation and compatible nginx state, point `current` to it, restart/reload as needed, and verify the old artifact/activation before reporting recovery. Reconciling canonical operator files is recovery bookkeeping only and must not substitute for restoring the unit selection. If no last-healthy release exists, leave the service inactive and restore prior host-file absence/content. Do not promote or delete the failed candidate’s recovery evidence or any generation still needed for diagnosis/rollback. Code rollback across a schema change is allowed only through the declared compatible rollback point. With signed sessions, additionally enforce the session-auth rollback floor and independent retirement ledger: an incompatible binary or activation with no currently allowed signing key cannot be selected as healthy recovery.

> **Cautions — final review #5 (unresolved):**
> - **A10:** on-disk, manager-loaded, and running unit selections are separate states. After unit replacement but before `daemon-reload`, an ordinary restart can still run the old loaded tuple while a cold boot selects the new on-disk tuple. Record all three states; test external restart and cold boot separately, then require convergence only after controlled reload/start. Do not assert an immediate new tuple for every interruption.
> - **A19:** a bounded individual status/HTTP probe is not a total startup policy. `Type=simple` can be active while dependencies are still initializing. Add an invocation-bound monotonic deadline, bounded transitional retries, and permanent-failure classification so a healthy slow start is not rolled back on its first refusal. Test startup just inside and beyond the deadline and an intervening restart.
For a one-shot installation failure, recover the compatible prior installed unit and trigger baseline (or prior absence on first creation), preserve legitimate in-flight occurrences and verify selection without launching the job. A missing future receipt alone cannot trigger rollback. Failure of an authorized business invocation is recorded against its actual occurrence and release.

Nginx reload debt follows the same durable rule independently. A failed or deferred action never produces a false healthy/success message; the explicitly consented `--no-restart`/inactive outcomes in section 2 are reported as `staged, not active`, not as cleared debt.

Installer `--check` catches config errors before activation; during normal ExecStart the main process returns 78 for permanent config errors so `RestartPreventExitStatus=78` suppresses automatic restart. Start limits still bound other failures. After correction, use documented `systemctl reset-failed` if required by host state and count real start attempts in the host test.

### Locks and crash recovery

- Hold an exclusive `flock` on `{{APP_DEPLOY_STATE_DIR}}/deploy.lock` across target resolution, fetch/fast-forward, re-exec, staging, migrations, managed-file commit, activation, health verification, and final state update. The lock descriptor survives exec; the lock file is never atomically replaced.
- Hold the backend deployment lock before the host-wide root-helper nginx lock, and never acquire the backend lock while holding the nginx lock. The nginx lock serializes unrelated host-site operations as well as this backend's managed site.
- The privileged helper serializes every service’s nginx preflight, live comparison, installation/restoration, `nginx -t`, reload, and loaded-config verification under one host-wide lock. The backend deployment lock does not replace this shared lock.
- The root grant CLI serializes its complete read/modify/write transaction on its separate never-replaced root-owned lock specified in [SECURITY.md](SECURITY.md).
- Crash or exec failure releases `flock`, but durable desired/pending records and unique backups remain. After reacquiring the locks, re-read actual files, unit state, loaded nginx behavior, process artifact ID, and transaction phase before deciding whether to resume or roll back. Never infer success from a subprocess having been launched.
- Only the transaction holding the relevant locks may promote baselines or clear its satisfied reasons. Stale transactions cannot discard newer work; unfamiliar live content becomes drift requiring reconciliation, not a backup overwrite or deletion.

## 10. Frontend atomic publication

This section applies only when `browser_ui=true`. The backend deployer owns static publication. Resolve `{{FRONTEND_SOURCE_DIR}}` and `{{FRONTEND_BUILD_DIR}}` independently from the backend staged release root, never from the control checkout, active release, or each other. The resolved source is the working directory for every bundled command; output must remain beneath source. Do not prepend the source prefix to a build path that already contains it. Reject absolute/escaping/aliased paths, symlinks, command/path collisions, and non-regular publication files before execution.

### Static no-build

1. Select `browser_ui.mode=static-no-build`; the output default is `frontend/public`. Require the checked-in output subtree and its explicit file manifest. No `index.html` is required except when `/` is supported; every other deep link needs a real HTML file or directory index.
2. Do not resolve or execute any package-manager, install, build, or development command field. No npm, package lock, node_modules, or frontend install/build subprocess is required. Validate this with those tools absent.
3. Validate the checked-in files and publish that output subtree through the common atomic algorithm below. Do not copy tests, template sources, deployment files, or the whole repository.

### Bundled static UI

1. Select `browser_ui.mode=bundled`; the output default is `frontend/dist`. Require the selected package manager's committed lockfile. Execute literal argv `{{FRONTEND_INSTALL_COMMAND}}` and then `{{FRONTEND_BUILD_COMMAND}}` without a shell as the backend deployer, both with cwd set to the resolved staged source and a fixed non-secret environment. Resolve each approved executable before mutation.
2. Verify both exit statuses, output manifest, required HTML entrypoint, referenced assets, and absence of unapproved secrets/source maps. Require fingerprinted assets beneath `/assets/`; missing assets must be capable of returning 404 rather than the HTML entrypoint.
3. Publish only the generated output through the common algorithm. A no-op matching release starts no install/build subprocess; a changed release builds in a new stage.

### Common static publication

1. Copy the selected static/no-build or bundled output to a new release directory beside `{{FRONTEND_DOCUMENT_ROOT}}`; no file is served while copying.
2. Validate ownership, modes, ancestor traversal, manifest, and referenced assets. nginx may read files but neither runtime nor deployer can mutate an already published release.
3. For bundled output, record a concrete browser asset compatibility window (duration and/or retained release count) in `DECISIONS.md` and the non-secret desired release state. Build the new publication's merged immutable-asset catalog from the current output plus every hashed asset referenced by every HTML release publicly served within the window, whether earlier than the candidate or the newer release being rolled back from. Record each asset's path, exact-byte SHA-256, and originating release, and retain each supported HTML release's asset-reference manifest and last-publicly-served timestamp independently of its full release directory. If the same pathname has different bytes, reject publication rather than changing an immutable URL. Validate that the merged catalog covers current/target HTML and every publicly served HTML release inside the window before switching.
4. Switch `{{FRONTEND_DOCUMENT_ROOT}}` with an atomic symlink/rename only during selected activation and after the static candidate validates; deferred staging never changes the served root. Retain bounded prior full releases for rollback. Keep every hashed asset in the active merged catalog for its entire compatibility window, even after its original full release is pruned; removing a prior directory must not strand an already-open page's lazy chunk URL.
5. Never serve directly from the `0750` private source checkout. A publication failure preserves the previous release symlink/root and pending debt.

Rollback is a new merged publication, not merely restoration of an older asset root. Before switching, preserve the currently served newer release's HTML/asset-reference manifest and last-publicly-served timestamp. Build and seal a rollback catalog from the rollback target's HTML plus the complete compatibility-window union, explicitly including every hashed asset from that newer rolled-back-from release; then atomically select the target HTML and this merged catalog. Validate both target and rolled-back-from references before activation. Prune neither the newer release's catalog entries nor its source assets while that release remains in the window.

The merged catalog works because every bundled asset URL is content-fingerprinted and identical paths have identical bytes. Non-hashed no-build assets revalidate and are not claimed immutable; if that mode requires old-page content compatibility, use explicitly versioned asset URLs instead. Expire old hashed assets only after the declared window and when no supported HTML/rollback release references them. Every `/assets/` miss returns a real 404, never the HTML entrypoint.

> **Cautions — final review #5 (unresolved):**
> - **N10:** ordinary nginx file ETags use mtime and length. Two different same-length no-build files with preserved mtimes can receive the same validator and return 304 for stale bytes after activation or rollback. Supply distinct content-aware validators/versioned URLs or another deliberate mutable-entry policy; test same-mtime/same-length changes through a real client/cache, including entry HTML.
> - **A14:** merged asset coverage proves loading, not API/WS or mutation compatibility across old/new tabs. Define the supported mixed-version protocol window or a pre-write version gate with safe input-preserving refresh. Exercise actual writes by A after upgrade and B after rollback.

## 11. nginx prerequisites and canonical site

This section applies only when `browser_ui=true`; that selection makes `{{DOMAIN}}`, `{{TLS_FULLCHAIN_FILE}}`, and `{{TLS_PRIVATE_KEY_FILE}}` required nonempty inputs. nginx, DNS, and certificate issuance/renewal are host prerequisites managed outside the project. The backend installer manages only `{{NGINX_SITE_FILE}}` and its declared frontend assets. It never overwrites unrelated sites, certificate keys, or global nginx configuration.

The site includes HTTPS redirect, TLS, security headers, body/timeouts, and proxying to {{BACKEND_BIND_HOST}}:{{BACKEND_PORT}}. The selected static mode adds its document root and either real-file handling or navigation-only SPA fallback. WebSocket and protected-download locations exist only when those features are enabled. The common example below is completed with exactly one static-mode alternative; remove every inactive location and resolve every value before validation.

<!-- guard:nginx-websocket-map -->
```nginx
# Place this host-wide-uniquely-named map in nginx http context, not inside a server block.
map $http_upgrade ${{NGINX_VARIABLE_PREFIX}}_connection_upgrade {
    default upgrade;
    ''      close;
}
```
<!-- endguard:nginx-websocket-map -->

```nginx
server {
    listen 80;
    server_name {{DOMAIN}};
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    http2 on;
    server_name {{DOMAIN}};

    ssl_certificate     {{TLS_FULLCHAIN_FILE}};
    ssl_certificate_key {{TLS_PRIVATE_KEY_FILE}};

    # The browser-only fragment supplies root/index when selected.
    client_max_body_size 10m;

    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Content-Security-Policy "default-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'" always;

    location = {{API_PREFIX}} {
        default_type application/json;
        return 404 '{"error":{"code":"unknown_route","message":"The requested API route does not exist.","details":{}}}';
    }

    # The selected WebSocket fragment is inserted here.

    location = /health {
        proxy_pass http://{{BACKEND_BIND_HOST}}:{{BACKEND_PORT}};
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location = /version {
        proxy_pass http://{{BACKEND_BIND_HOST}}:{{BACKEND_PORT}};
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location ^~ {{API_PREFIX}}/ {
        error_page 413 = @api_request_too_large;
        error_page 502 = @api_upstream_unavailable;
        error_page 503 = @api_not_ready;
        error_page 504 = @api_upstream_timeout;
        proxy_pass http://{{BACKEND_BIND_HOST}}:{{BACKEND_PORT}};
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_connect_timeout 5s;
        proxy_read_timeout 30s;
    }

    # The selected protected-download fragment is inserted here.

    location @api_request_too_large {
        default_type application/json;
        return 413 '{"error":{"code":"request_too_large","message":"The request exceeds the size limit.","details":{}}}';
    }
    location @api_upstream_unavailable {
        default_type application/json;
        return 502 '{"error":{"code":"upstream_unavailable","message":"The service is temporarily unavailable.","details":{}}}';
    }
    location @api_not_ready {
        default_type application/json;
        return 503 '{"error":{"code":"not_ready","message":"The service is not ready.","details":{}}}';
    }
    location @api_upstream_timeout {
        default_type application/json;
        return 504 '{"error":{"code":"upstream_timeout","message":"The service did not respond in time.","details":{}}}';
    }

    # Insert exactly one selected browser/API-only location alternative below.
}
```

Assemble the following explicitly guarded fragments at their marked positions inside the common server, then validate the complete result. Omit each fragment and its markers when its predicate is false.

<!-- guard:nginx-browser-root -->
For `browser_ui=true`, insert these directives at the browser-root marker:

```nginx
root {{FRONTEND_DOCUMENT_ROOT}};
index index.html;
```
<!-- endguard:nginx-browser-root -->

<!-- guard:nginx-websocket-location -->
For `websockets=true`, insert this location at the WebSocket marker:

```nginx
location = {{WS_PATH}} {
    error_page 413 = @api_request_too_large;
    error_page 502 = @api_upstream_unavailable;
    error_page 503 = @api_not_ready;
    error_page 504 = @api_upstream_timeout;
    proxy_pass http://{{BACKEND_BIND_HOST}}:{{BACKEND_PORT}};
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection ${{NGINX_VARIABLE_PREFIX}}_connection_upgrade;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_read_timeout 75s;
}
```
<!-- endguard:nginx-websocket-location -->

<!-- guard:nginx-protected-download -->
For `protected_downloads=true`, insert this location at the protected-download marker:

```nginx
location /protected/ {
    internal;
    alias {{PROTECTED_DOWNLOAD_DIR}}/;
}
```
<!-- endguard:nginx-protected-download -->

Choose exactly one alternative for the final comment in the common server. Every location with its own `add_header` reasserts all server security headers; the complete required set is shown rather than assumed to inherit. Adapt CSP to actual asset/connect requirements without unsafe broadening.

The bare API prefix deliberately returns JSON 404 instead of redirecting into the UI; `^~` keeps paths below the slash prefix out of static/SPA handling. The named `error_page` handlers make the managed 413/502/503/504 API and WebSocket-handshake failures JSON with their original status class. Keep those handlers scoped to API/WS locations so a missing static asset never receives an API response. Other intermediaries and uncontrolled nginx errors can still emit HTML or empty bodies, which clients must handle. The proxy replaces inbound forwarding chains with `$remote_addr`; the application trusts that header only under the peer/chain rules in [SECURITY.md](SECURITY.md). Any explicitly added trusted CDN uses a reviewed real-IP configuration before this assignment, never unconditional client-header append.

<!-- guard:nginx-static-no-build -->
**Static no-build:** real files and directory indexes only; a deep link has a real target and an absent asset is 404.

```nginx
location /assets/ {
    try_files $uri =404;
    add_header Cache-Control "no-cache" always;
    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Content-Security-Policy "default-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'" always;
}
location / {
    try_files $uri $uri/ =404;
    add_header Cache-Control "no-cache" always;
    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Content-Security-Policy "default-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'" always;
}
```

<!-- endguard:nginx-static-no-build -->

<!-- guard:nginx-bundled -->
**Bundled:** all files beneath `/assets/` must be content-hashed; an absent one is 404. `/index.html` fallback is only for a GET/HEAD navigation that explicitly accepts HTML and whose URI appears in the reviewed client-route map; if the build is not an SPA, use the no-build `=404` block instead. Replace the two example routes with the actual enumerated routes and retain these maps only for bundled SPA mode:

```nginx
# Place these maps in nginx http context, not inside a server block.
map $uri ${{NGINX_VARIABLE_PREFIX}}_client_route {
    default 0;
    /app 1;
    /app/settings 1;
}
map $http_accept ${{NGINX_VARIABLE_PREFIX}}_accepts_html {
    default 0;
    ~*text/html 1;
}
map "$request_method:${{NGINX_VARIABLE_PREFIX}}_accepts_html:${{NGINX_VARIABLE_PREFIX}}_client_route" ${{NGINX_VARIABLE_PREFIX}}_spa_navigation {
    default 0;
    GET:1:1 1;
    HEAD:1:1 1;
}
```

Every http-level map and derived variable uses `{{NGINX_VARIABLE_PREFIX}}` from the globally unique normalized site ID; this includes WebSocket upgrade and SPA variables. Reject normalized/case-folded collisions before mutation. A host-wide nginx lock serializes changes but is not a namespace. Load at least two sites with different SPA routes into one real nginx and verify route isolation and independent WebSocket behavior.

```nginx
location /assets/ {
    try_files $uri =404;
    error_page 404 = @asset_not_found;
    add_header Cache-Control "public, max-age=31536000, immutable";
    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Content-Security-Policy "default-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'" always;
}
location @asset_not_found {
    default_type application/octet-stream;
    add_header Cache-Control "no-store" always;
    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Content-Security-Policy "default-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'" always;
    return 404;
}
location / {
    try_files $uri $uri/ @client_navigation;
    add_header Cache-Control "no-cache" always;
    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header Content-Security-Policy "default-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'" always;
}
location @client_navigation {
    if (${{NGINX_VARIABLE_PREFIX}}_spa_navigation = 0) {
        return 404;
    }
    try_files /index.html =404;
}
```

The `if` contains only a safe return decision. `/assets/` has its own terminal `=404` and never enters `@client_navigation`; missing files, non-navigation requests, unlisted routes, and responses without an HTML `Accept` header likewise receive no SPA document. The immutable `Cache-Control` deliberately omits `always`: nginx applies it to successful/content-addressed responses, including supported 304 responses, but not the 404. The named miss handler alone emits `Cache-Control: no-store` with all security headers and no SPA document. Test 200/304/404 and repeat a previously missing URL through a real cache after publication. The retained merged-asset catalog keeps older hashed chunks addressable under `/assets/` for the declared compatibility window.

> **Caution — final review #5, A16 (unresolved):** `@client_navigation` has no explicit fallback-HTML cache policy, while no-build `no-cache ... always` conflicts with the universal missing-asset `no-store` activation assertion. Do not apply one 404-header expectation to both modes or roll back a compliant no-build response. Define each mode's 200/conditional/missing/deep-link contract and verify it through real nginx and a real cache before treating this release gate as usable.

<!-- endguard:nginx-bundled -->

<!-- guard:nginx-protected-download-contract -->
`X-Accel-Redirect` is emitted only by the backend after route and resource authorization. The backend is both authorizer and artifact writer; it maps a validated opaque ID to a canonical path contained beneath {{PROTECTED_DOWNLOAD_DIR}} and never trusts an unvalidated redirect header. Clients never supply an arbitrary internal path. The backend runtime creates every nested directory with setgid mode `2750` and the inherited nginx group (or an explicitly equivalent tested default ACL), creates its temporary file in the same destination directory, sets that file to `0640`, and atomically renames it within the tree. Thus both initial creation and replacement retain nginx readability; neither may depend on install-time ownership alone. The `internal` location prevents direct external access.
<!-- endguard:nginx-protected-download-contract -->

## 12. Safe nginx live update, first install, and rollback

The managed site identifier is `{{NGINX_SITE_NAME}}`. The deployer-owned state records a tri-state baseline: `absent`, `present` with exact last-healthy content/hash, or `unmanaged` pending explicit adoption. Every transaction has unique backups; no fixed `.bak` pathname can be replaced by another deployer. Read-only preflight may inspect state, but the root helper performs candidate validation and this entire live sequence under the host-wide nginx lock only during selected activation. A deferred update leaves live/loaded configuration and enablement unchanged.

1. Run `nginx -t` before mutation. An already invalid host configuration aborts the managed update; do not delete an unfamiliar bad include to make progress.
2. Render a non-authoritative preview outside active include globs in the transaction state directory. Reject symlinks, unresolved values, and path/name collisions. The helper validates the typed request against root policy and independently renders the exact candidate bytes; a deployer-supplied unit/nginx file is never installed verbatim.
3. Compare actual live state with the recorded baseline:
   - No live file, baseline `absent`, and a new candidate is **first creation**. Persist the prior-absence recovery record before installation.
   - Live matches a `present` baseline and differs from the candidate is an **eligible managed update**. Preserve exact bytes in the unique transaction backup.
   - Live identical to candidate is a no-op only after loaded health and owed-action checks pass.
   - Any existing file without a matching baseline, including a pre-existing unmanaged file, is **drift/adoption required**. Preserve it, emit the non-active candidate, record pending work, and stop. An operator must review/merge it and explicitly authorize adoption; a successful write alone never promotes an unmanaged file to a baseline.
4. For eligible first creation or managed update, record pending reload/activation reasons before mutation. If activation is not selected, stop before any live write. Otherwise, under the host lock, have the helper rerender from the immutable typed snapshot, require byte identity with the validated preview, and atomically install its root-owned `0644` bytes.
5. Run `nginx -t`. On failure, restore the exact prior state: replace the prior managed bytes, or remove only the file this transaction created after re-checking its identity when the prior state was `absent`. Never restore a nonexistent backup and never remove an unfamiliar/concurrently replaced file. Run `nginx -t` again to prove recovered on-disk state; do not reload the candidate or activate the coupled backend.
6. Only after every required application/unit/nginx candidate validates, reload nginx when content changed. If reload or subsequent health verification fails, again restore exact prior bytes or prior absence, run `nginx -t`, reload the recovered configuration, and verify loaded behavior. Keep {{PENDING_RELOAD_FILE}} and the desired release pending; retain the previous last-healthy baseline.
7. Verify the backend through the status/PID/artifact gate above. Verify the intended HTTPS instance's selected static entrypoint and public API health/artifact, plus the direct backend health/artifact. For bundled mode, branch on verified publication history: on first creation with no prior publication, request a current manifest-listed hashed asset and require its exact current bytes and JavaScript MIME type; on an update with a verified prior publication, additionally request its retained lazy chunk and require exact prior bytes/MIME. On rollback, validate the newly activated target-plus-compatibility-window catalog by requesting both a rollback-target asset and a previously unfetched lazy asset from the newer rolled-back-from release, requiring exact bytes/MIME and no HTML fallback. In all cases request a nonexistent asset and require a true 404 with `Cache-Control: no-store` and no HTML fallback. Never invent or require a previous chunk when none existed. Verify WebSocket handshake, protected downloads, headers, and other mode-specific cache/404 behavior only when selected. Only then promote the new baseline and clear satisfied debt. If recovery itself fails, return a critical nonzero result with backup/state paths and required manual recovery; never claim rollback succeeded.

The running nginx keeps its previous loaded configuration during candidate validation. After an on-disk restoration, the recovered configuration must also pass `nginx -t` and be successfully reloaded before loaded behavior is considered recovered. First-install rollback restores absence rather than inventing a backup or prior asset; unmanaged files remain untouched until adoption. First update and rollback are distinct scenarios: the former proves retained prior content when it exists, and the latter restores the exact prior site/HTML through a merged catalog that retains every publicly served compatibility-window release, including the newer rolled-back-from release's assets, and verifies their loaded behavior.

TLS certificate issuance, renewal, and renewal hooks are managed outside the project. The external host certificate owner reloads nginx under the host lock. After reload, the project checks only that nginx loaded its configuration and the intended HTTPS route responds; it does not validate certificate chain/hostname, assert a new public-certificate identity, or manage CA revocation. No private-key contents or credentials enter installer logs.

## 13. High-risk maintenance migrations

For host/service configuration migrations outside ordinary SQL:

- Perform explicit version/tool/config preflight before stopping anything.
- Require a maintenance window when live apply interrupts service.
- Write unique owner-only backups and a recovery record containing enough pre/post state to resume safely.
- Merge rather than rebuild unknown/local directives; validate the complete result before write.
- Stop only the owning process, atomically write, apply at most once, and re-read actual live state to verify semantic values.
- On failure restore exact original bytes and verify original live state before restarting. If restoration fails, leave service stopped and report backup/recovery paths.
- Bound subprocesses and avoid key/credential regeneration on resume.
- Provide explicit skip/dry-run behavior. Ordinary install and dry-run never accidentally execute the disruptive migration.

## 14. Operator verification and failure matrix

Useful read-only commands after adaptation, only for selected backend artifacts and the authorized environment. Resolve `<active-config>` and `<active-secret-dir>` from `last-healthy.json` for the verified daemon or `installed.json` for the verified one-shot selection; never substitute canonical operator paths. Omit one-shot status commands and all inapplicable listener/nginx fragments:

```sh
sudo -u {{APP_OS_USER}} -- {{APP_VENV}}/bin/python -m {{PACKAGE_NAME}} --check --config <active-config> --secret-dir <active-secret-dir>
{{APP_VENV}}/bin/python -m {{PACKAGE_NAME}} --status --socket /run/{{SERVICE_NAME}}-status.sock
# Append the exact installed companion unit path when the verified selection has one.
sudo systemd-analyze verify /etc/systemd/system/{{APP_UNIT_NAME}}
systemctl status {{APP_UNIT_NAME}}
journalctl -u {{APP_UNIT_NAME}}
```

<!-- guard:deployment-nginx-operator -->
```sh
sudo nginx -t
```
<!-- endguard:deployment-nginx-operator -->

<!-- guard:deployment-http-operator -->
```sh
curl --fail-with-body --silent --show-error http://{{BACKEND_BIND_HOST}}:{{BACKEND_PORT}}/health
curl --fail-with-body --silent --show-error http://{{BACKEND_BIND_HOST}}:{{BACKEND_PORT}}/version
```
<!-- endguard:deployment-http-operator -->

These commands are transport examples, not the completion assertion. Automation parses health/version JSON and checks it against the intended systemd PID/instance and expected artifact as specified above. A one-shot headless product runs its real synthetic operation in first-slice acceptance instead of `--status`; with an existing invocation, deployment verification only reads its authorized matching durable receipt and never repeats a customer effect. After nonexecuting verification, an installed selection awaiting its own receipt reports `installed, awaiting first run` on first install or `updated, awaiting first run` on update. A long-running headless unit uses local status without any curl.

<!-- guard:deployment-public-operator -->
Public `{{PUBLIC_BASE_URL}}/health` is an additional ingress check only and never substitutes for direct backend probes.
<!-- endguard:deployment-public-operator -->

| Failure | Required result |
| --- | --- |
| No Python 3.13+ bootstrap/venv candidate | Fail before release/host mutation; list candidates/fix |
| Update re-exec fails | Desired target and old active release persist; nonzero; no host reconciliation or normal success |
| Crash after fast-forward or staging | Next run recovers the pinned target without requiring a new HEAD delta; old real release remains active |
| Fresh host bootstrap | Root-owned helper/policy/templates, deployer, protected parents, and permanent lock exist before deployer code runs; fixed checkout is deployer-owned; no project code runs as root |
| Second run of an intact applied release | No new transaction, fetch/FETCH_HEAD bookkeeping, install subprocess, managed-file/state/generation/enablement write, or lock replacement; read-only checks pass |
| Privileged helper receives unknown/out-of-policy/changed/cross-service request | Fail before mutation; only exact helper-rendered bytes from root policy/templates and immutable snapshot are eligible |
| Deferred update followed by daemon reload, reboot, or external restart | Old real release and its unit-selected activation config/credential generation remain selected; enabled state is unchanged; candidate stays staged and debt survives |
| Activation generation/canonical config published, then reboot before unit replacement | Old unit still boots old release/config/credential generation as one tuple; canonical operator changes cannot leak into it; inspect actual first-process activation identity |
| Credential created/reset while installer waits for lock | Re-read identity/generation/action after lock; discard stale prompt or report reset-generation conflict; preserve intervening write |
| One-shot first installation has no prior invocation/receipt | Verify executable, selected activation config/credentials, literal unit/argv, and trigger without running the job; report exactly `installed, awaiting first run`, retain the first-run obligation, and make zero customer business effects |
| Armed timer or selected manual/path job updated before B has a receipt | Keep A evidence separate, verify the actual B selection and preserve the intended trigger state. Report `updated, awaiting first run` after selection. An intact rerun makes zero writes or business calls. |
| One-shot verification interrupted after effect but before receipt | Reconcile by stable invocation/idempotency ID; exactly one logical business effect; deployment verification itself submits nothing |
| Concurrent deploy/grant transactions | Required pre-created locks serialize work; stale/unknown content is preserved for recovery |
| Secret prompt EOF/non-interactive missing | No partial new value; old value preserved; Telegram temp login artifacts removed |
| Credential generation changes without config diff | Registry-selected activation debt is durable; restart/reload/next-deploy-only connection and fresh authenticated proof are required before clearing it |
| Rotation activation fails, then reruns | Pending generation survives; old credential is restored only while externally valid or the revoke-first interruption remains explicit; rerun proves the new runtime connection and records the external old-credential outcome separately |
| Two secret kinds resolve to one pathname | Fail before reading the existing value, prompting, locking, or mutation; no nonempty credential reuse or unlisted alias |
| Custom runtime data path | StateDirectory is omitted; helper alone reconciles the exact custom path as runtime `0750`; real first-start/restart modes pass and no unused default state path is created |
| INI parse/decode/symlink/merge mismatch | Live untouched; non-active candidate and pending activation |
| Unit invalid/drifted | Prior unit and real release active; non-active final-basename candidate; no restart |
| Invalid INI on normal start | Main process exits 78 once without restart; correction and reset-failed recover as documented |
| Migration/hook fails | Runs only as deployer; database lock/ledger reconcile actual commit state; no broker step or activation; old real release untouched |
| Later broker/config/nginx/activation fails after committed expand migration | No schema rollback; compatible old reads/writes continue on its real release; coupled artifacts recover, debt and last safe rollback boundary persist |
| Broker auth/topology fails | Bounded failure; accepted backlog survives argument drift without delete/redeclare; activation debt retained |
| nginx candidate invalid after first creation | Remove only this transaction’s new file, restore prior absence, and validate; no reload/backend restart |
| nginx candidate invalid after managed update | Restore exact unique backup and validate; no reload/backend restart |
| Existing unmanaged nginx file/live drift | No overwrite or deletion; candidate/adoption request and coupled actions deferred |
| Reload/restart/post-activation health fails | Nonzero/degraded; pending reason retained; restore/reload compatible last-healthy state or prior absence |
| Public nginx is healthy but the backend fails, returns degraded, or reports another artifact/instance | Backend activation debt remains; public/curl success cannot clear it; run direct backend status/health and recover its intended unit |
| First bundled creation has no prior publication | Require a current manifest-listed asset's exact bytes/MIME and a missing asset's 404/no-store; do not request a nonexistent prior chunk |
| Old page requests a retained lazy chunk after an update | Return that chunk's exact prior bytes/MIME from the merged catalog; an absent asset returns 404/no-store, never `index.html` |
| Tab opened on the newer build fetches a lazy route only after rollback | Serve the previously unfetched newer chunk's exact bytes/MIME from the rollback target-plus-rolled-back-from merged catalog; never fall back to HTML or discard the newer release's assets during the compatibility window |
| Rerun after failure with no new changes | Retry or explicitly defer owed actions according to flags; never claim healthy no-op success |

Deployment completion requires real runtime/deployer/root positive and negative permission checks, the expected running backend artifact, dependency reproducibility, concurrency, and activation/idempotency evidence from [TESTING.md](TESTING.md), not only successful installer exit. Add selected frontend/API/WS checks only for enabled listeners and the requested environment. A headless job/CLI proves its real product operation and failure path without acquiring HTTP health endpoints.
