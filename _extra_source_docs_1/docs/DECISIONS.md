# Decisions log

Running, append-only log of decisions and directives — the project's committed
"memory" (project rule 1). Newest first. Keep entries short (ADR-style). When a
later decision supersedes an earlier one, add a new entry and mark the old one
superseded rather than deleting it.

---

## 2026-09-09 — hh vacancy versioning moves to a frozen content-essence hash

**Context:** the same-day `hh_vacancy` decision below versioned a vacancy by
`(vacancy_id, published_at, name)` and **deliberately kept no content hash**, reasoning that the
HH `snippet` is query-highlighted and a raw hash would manufacture false versions. The owner has
reversed that: a vacancy's *essence* — its title plus the two snippet halves — should drive
versioning, so a snippet/title edit that leaves `published_at` untouched is now a new version.

**Decisions:**

- **Frozen essence hash `content_hash` (scheme `hhv1`).** `sha256` (lowercase hex) over the
  canonical string `hhv1\nname:…\nreq:…\nresp:…`, each field run through a frozen `norm()`: strip
  **all** HTML, map every non-alphanumeric char (punctuation, symbols, newlines, whitespace) to a
  space, collapse runs to one space, lowercase (`hh.vacancies.content_hash` / `_norm_hash_field`).
  The `hhv1` tag **freezes** the algorithm — any future change ships as a new tag (`hhv2`, …),
  never an in-place tweak, so stored hashes stay interpretable and old rows are never silently
  re-versioned.
- **Version key is now `(vacancy_id, published_at, content_hash)`** (migration
  `0004_vacancy_hash.sql`, supersedes 0003's key). `vacancy_id` stays identity so distinct
  vacancies never collide; `(published_at, content_hash)` versions it within a vacancy. `name` is
  **demoted** from the key to a promoted, re-projecting column (the hash carries the title); it
  stays `NOT NULL`, and `VacancyRepo.store` still skips a row missing `id`/`published_at`/`name`.
- **Indexes (owner requirement).** `vacancy_id` is served by the PK's leading column (no standalone
  index); a dedicated `hh_vacancy_employer_id_idx` is added.
- **Destructive migration — pilot data erased (owner's call).** `0004` does `DROP TABLE … ;
  CREATE TABLE …`: a back-fill is impossible (the frozen hash needs the snippet text and the old
  rows were keyed on `name`), and the prod contents are disposable pilot data.
- **Accepted residual risk.** The aggressive `norm()` makes the hash fuzzier — two vacancies
  differing only in punctuation/case collapse to one essence, and HH's snippet *excerpt selection*
  can still differ across *different* search queries — so some false or merged versions remain
  possible. Acceptable to the owner in exchange for essence-based versioning.
- **Review hardening, finalized as `hhv1` before first commit.** A max-effort review of this same
  change surfaced refinements; because `hhv1` had never been committed (0004 rebuilds the table and
  the pilot data is disposable), they were folded in as the *definition* of `hhv1`, not a post-freeze
  tweak — the freeze clock starts at this commit. Folded in: `norm()` now **NFC-normalizes** (the
  same text in a different Unicode composition hashed differently before — a false new version), and
  treats **only `None`** as absent (a falsy-but-present value such as `0` no longer collapses to
  `""`). Separately, `summary_to_row` now coerces a non-dict `employer`/`area`/`snippet` to `{}`
  (`_as_dict`): a drifted scalar there used to raise `AttributeError`, which — because row-building
  runs *before* `store()`'s batch `try` — escaped the per-row fallback and dropped the whole search
  page instead of the one bad item.
- **Kept `norm()`'s decode-entities-*before*-stripping-tags order (rejected the strip-first
  alternative).** The review flagged that unescape-first can delete escaped literal text shaped like
  a tag (`&lt;3 years&gt;` → `<3 years>` → stripped as a pseudo-tag). The trade is symmetric —
  strip-first instead leaks escaped *markup* tag-names as stray letters (`&lt;b&gt;` → `b`) — and the
  owner kept the authored order: escaped literal angle-bracket text is the rarer case, and the
  residual fuzziness is already covered by "Accepted residual risk" above. Any real change here would
  ship as `hhv2`, never in place.
- **hh bumps MINOR** (feature, rule 9). The migration self-applies via the existing
  `provision_extra` hook — no install/update code change.

---

## 2026-09-09 — a malformed config can no longer crash-loop a service (config-boot hardening)

**Context:** a live `hh` went into a systemd restart-loop after `/etc/jobsearcher/hh.ini` acquired
a line above its first `[section]` (a header that lost its `#`). `configparser` rejected the whole
file, the service died at startup with a raw traceback, `Restart=on-failure` looped it every 3 s,
and `update` — which *detects* the unparseable live file and surfaces a clean `hh.ini.new` — still
restarted the unit into the crash-loop. Config is read only at startup, so the bad file (a
hand-edit; the tooling never writes an uncommented header and the merge is `configparser`-gated)
sat latent until the next restart. Defence in depth, in the shared runtime + unit so every service
inherits it:

- **The runtime fails a bad config legibly, with a distinct exit code.** `config.load_config`
  raises `ConfigError` (naming the file and the fix) instead of leaking a traceback; the runner
  prints one line and exits **`EX_CONFIG` (78)**.
- **A `--check` preflight** (`python -m <pkg> --check`) validates that the config loads and exits
  without starting the service — used by the unit and by an admin after a hand-edit.
- **The unit refuses to start on a bad config and stops looping.** `ExecStartPre=… --check` gates
  every start (including a manual `systemctl restart`); `StartLimitIntervalSec`/`StartLimitBurst`
  park the unit in `failed` instead of looping forever; `RestartPreventExitStatus=78` makes a
  config error permanent. Applied to `hh.service`, `telegram-bot.service`, and the skeleton.
- **`update` refuses to restart onto a config it cannot parse.** The running service keeps its
  in-memory config and the run fails with the fix (template at `<svc>.ini.new`); the owed restart
  defers like `--no-restart`. The fresh-install write path is now also `configparser`-gated, so
  provisioning can never publish an unparseable `<svc>.ini`.
- **Deliberately NOT loosening the parser.** Tolerating leading prose would mask real corruption
  (a truncated file, a value line above its section silently dropped). Fail clearly, don't restart
  into it, stop the loop — never "parse anything".

**Versions:** `template-service-boilerplate` MINOR (`0.9.1 → 0.10.0`, the new `--check` capability +
restart gate); `hh` and `telegram-bot` PATCH (adopt the hardened unit).

---

## 2026-09-09 — hh persists search-reply vacancy summaries (`hh_vacancy`)

**Context:** the vacancy-search loop fetched HH `GET /vacancies` summary items, logged counts +
the first few titles, and discarded them (the "writer role" was deferred). First step of that
role: store the **short descriptions** of the vacancies a search returns, keeping change history.

**Decisions:**

- **New table `hh_vacancy` (migration `0003_vacancy.sql`).** One row per **version** of a
  vacancy, PK **`(vacancy_id, published_at, name)`** — a new row is written when the title
  (`name`) or the HH publish time (`published_at`) changes; an unchanged re-observation only
  bumps `last_seen_at`. **[PK SUPERSEDED 2026-09-09 by `0004_vacancy_hash.sql` →
  `(vacancy_id, published_at, content_hash)`; see the entry above.]** `vacancy_id` is **`bigint`** (HH ids are numeric strings, no leading
  zeros; cast on write).
- **No content hash — deliberate** (owner's call among the options). **[SUPERSEDED 2026-09-09 —
  hh now versions on a frozen essence hash `content_hash`; see the entry above.]** The HH `snippet`
  (requirement/responsibility — the "short description") is a **query-highlighted** excerpt, so
  it varies between searches for an unchanged vacancy; hashing it would manufacture false
  versions. `name`/`published_at` are the stable content signals. Cost: an edit that bumps neither
  `name` nor `published_at` (a snippet re-highlight, or a salary/flags/employer tweak) is treated as
  the same version — **every** promoted column re-projects in place from the latest item, so no typed
  column drifts from `raw`; per-edit history *within* a version is not kept in the summary tier —
  that belongs to the full-detail fetch / the future `vacancy-store`.
- **The `snippet` needs no query flag.** It is summary-only and present by default in every list
  item (it is *not* in vacancy-spec's opt-in-flag table), so the existing minimal search already
  receives it — no `client.py` change was needed to obtain short descriptions.
- **Lean promoted columns + a `raw jsonb` tail.** Only the fields the pipeline filters/matches on
  are typed columns (identity, employer, area, salary, the snippet, `published_at`/`created_at`,
  `alternate_url`, `archived`, plus owner-picked `has_test` + `response_letter_required`); the
  **whole item** is kept in `raw jsonb` and any further field can be promoted later with an
  additive migration. This is the **project's first `jsonb` column** and **first secondary index**
  (`hh_vacancy_last_seen_idx`). asyncpg gets a `jsonb` codec registered on the pool (`db._register_codecs`).
- **Write path.** Pure projection `vacancies.summary_to_row` → `db.VacancyRepo.store` (whitelist-built,
  injection-safe batched `executemany` upsert, mirroring `AccountRepo`). The batch is **atomic**, so
  one drift-corrupt item would roll back the whole page; on a batch failure the store falls back to
  per-row writes (a single bad item drops alone, logged `vacancy_rows_dropped`) and re-raises only
  when nothing lands. Items missing the version key — including a naive/offsetless `published_at`,
  dropped rather than stored at a shifted instant — are skipped and logged (`vacancy_skipped`).
  Threaded into the search loop as an optional `store` callable (`search.run_search_loop(..., store=)`);
  a store failure is logged (`vacancy_store_failed`) and swallowed so a DB hiccup never fails a search
  pass. Wired in `service.py` only when the service owns the pool.
- **hh bumps MINOR (`0.10.0 → 0.11.0`)** as a feature (rule 9). Migrations apply themselves via the
  existing `provision_extra` hook — no install/update code change.

---

## 2026-08-26 — hh vacancy search has a mode: enabled / disabled / managed

**Context:** the vacancy-search loop was unconditionally spawned and self-timed. The owner asked
for a config knob to enable / disable it, and a third **broker-controlled ("managed")** mode.

**Decisions:**

- **`[search] mode` is a tri-state** (`search.search_mode`, default `enabled`). `enabled` keeps the
  autonomous self-timed loop (the pre-knob behaviour); `disabled` never spawns it; `managed` spawns
  it **paused** and lets the broker drive it. A typo logs `bad_search_mode` and falls back to
  `enabled` — same "raise/log-and-fall-back" convention as `interval_params`. No enum accessor
  exists in the shared `Config`, so the choice is validated in `search.py`.
- **"Managed" is an on/off switch, not an external scheduler** (owner's choice among the options).
  In managed mode the loop keeps its own lognormal cadence but boots off; a `SearchControl`
  (`search.py`) exposes `start()` / `stop()` / `trigger_now()` over one `asyncio.Event`. New
  **service-wide** broker commands drive it: `command.hh.search_start` / `search_stop` (toggle the
  repeat) and `command.hh.search_now` (one immediate pass, honoured even while paused). They carry
  **no `profile`** — search is one service-level loop — so `broker._dispatch` routes them straight
  to the control ahead of profile resolution; in `enabled`/`disabled` they are a logged no-op.
- **Contract bump is a PATCH, `0.3.0 → 0.3.1`.** The three commands reuse the existing
  `command.hh.*` binding on `hh.commands` — no new queue, binding, or payload change — which
  `contract-queue-broker`'s own compat policy classifies as additive/PATCH. **telegram-bot keeps
  its `^0.3` caret** (it consumes none of the new keys), but **hh's floor rises to `^0.3.1`**:
  `broker.py` loads the `search_*` routing keys unconditionally at start and raises if any is
  missing, so hh now genuinely *requires* 0.3.1. A plain `^0.3` would let a 0.3.0 contract pass
  the rule-10 compat gate and then crash hh's topology load on boot. hh + the contract are
  committed together so a `git pull` brings both.
- **hh bumps MINOR (`0.9.0 → 0.10.0`)** as a feature (rule 9). Lives in `hh/src/hh/search.py`
  (`search_mode`, `SearchControl`, the gated `run_search_loop`), `broker.py` (`_SEARCH_COMMANDS`,
  `set_search_control`, `_dispatch_search`), and `service.py` (mode → control → conditional spawn).

## 2026-08-26 — hh search interval is lognormal, not uniform

**Context:** the vacancy-search loop waited a `random.uniform(min, max)` gap between passes — a
flat window with hard walls at both ends, which reads as machine-timed. The owner asked for a
right-skewed, human-looking cadence: most gaps near a typical value, an occasional longer one.

**Decisions:**

- **The gap is drawn from a lognormal distribution**, parameterized by exactly two owner-chosen
  knobs: `vacancy_search_interval_p95` (the delay 95% of searches fall under) and
  `vacancy_search_interval_sigma` (σ, the log-space spread — "how condensed" the curve is).
  Fixing the P95 pins the location: `μ = ln(p95) − σ·z95`, `z95 = Φ⁻¹(0.95) ≈ 1.64485`, so the
  configured p95 *is* the draw's 95th percentile. Sampled with stdlib `random.lognormvariate`
  — **no numpy** (an unbounded distribution needs no new dependency).
- **The two existing keys are reinterpreted as safety clamps**, not removed:
  `vacancy_search_interval_min` → hard floor (never search faster), `vacancy_search_interval_max`
  → hard cap (bound the rare long tail). Validation requires `min ≤ p95 ≤ max`; a bad config
  falls back to defaults and logs `bad_interval`, same as before. Lives in
  `hh/src/hh/search.py` as `interval_params()` + `next_interval()`.
- **Rollout:** `update.py`'s config merge adds the two new keys to an existing `hh.ini` but keeps
  the operator's current `min`/`max` verbatim — and those now act as floor/cap. So `install.py`/
  `update.py` **actively warn** (hh's post-provision hook, `provision_extra._warn_search_interval`)
  when the live `min`/`max` sit badly against `p95`: a config hh would reject (floor/cap don't
  bracket `p95` ⇒ fallback to the 45 s default, i.e. *faster* polling) or one that clamps a large
  share of draws onto the boundary. Content-based, so it stays silent on a healthy config and
  stops once the operator reconciles the values — never a warning on every run, and the
  reconciliation is surfaced by the tooling rather than left to a caveat nobody reads.

## 2026-08-26 — Model the HH vacancy object as two shapes (summary vs full)

**Context:** a `git subtree pull` of `docs/hhtracker` brought in upstream **vacancy-spec 0.1.0**,
a capture-validated spec for the HH vacancy JSON object. Its headline: list endpoints return a
**summary** object and `GET /vacancies/{id}` a **full** object, and they are *distinct
projections of the same vacancy* — not a subset/superset pair. Each carries fields the other
never does (summary: `snippet`, `url`, `skills_match`, `manager_activity`, the `adv_*` trio;
full: `description`, `key_skills`, `test`, `billing_type`, …), and some shared sub-objects
(`counters`, `employer`, `address`, `contacts`) change shape between them. The owner asked to
implement that knowledge into `hh`.

**Decisions:**

- **The two shapes live as code in `src/hh/vacancies.py`.** Schema-name constants, the three
  documented field-group deltas (`DETAIL_ONLY` / `SUMMARY_ONLY` / `SHARED_SHAPE_DIFFERS`), and
  `shape_of()` — a classifier keyed off **structural** markers (`url`/`snippet` ⇒ summary,
  `description`/`key_skills` ⇒ full), returning `summary` / `full` / `unknown`. The spec's rule
  "model them as two types, never collapse them" becomes the module's contract; the future
  formatter/writer path and a later detail fetch consume it.
- **Vacancy schemas are vendored into their own sibling dir behind their own gate.**
  `provision_extra` now vendors `docs/hhtracker/vacancy-spec/schemas/` into
  `vendor/hh-vacancy-schemas/` (gitignored, stamped) behind `VACANCY_SPEC_CONSTRAINT = "^0.1"`,
  parallel to the existing auth-flow-spec `^0.2` gate — a subtree pull that crosses either
  breaking axis fails the install. `schemas.py` scans **both** dirs into **one** registry so the
  envelope's cross-file `$ref` to the summary resolves, and tracks each schema's owning-package
  version so a `schema_mismatch` reports the right one (the two packages version apart).
- **The search path checks the envelope structurally, and does NOT strict-validate items.**
  `search_vacancies` now checks the envelope against its five documented required keys
  (`vacancies.ENVELOPE_KEYS`, from `vacancy-list.envelope.response`). It deliberately does **not**
  validate each `items[]` entry against `vacancy-summary`: several summary fields are gated behind
  query flags or a user token the app sets and hh's minimal search does not (`with_skills_match`,
  `responses_count_enabled`, `with_chat_info`, …), so a live item legitimately omits them, and
  strict validation would fire `schema_mismatch` on every ordinary search — the exact false alarm
  the 2026-08-24 logging entry (and §9's own docstring) warns trains a reader to ignore. The loop
  uses `shape_of()` for the one **unambiguous** drift instead: a list endpoint returning
  detail-shaped items (`search_full_shaped`).
- **Partly supersedes** the 2026-08-24 "No hand-authored `/vacancies` JSON Schema" note: there is
  now a vendored, capture-validated vacancy schema (so the objection "no capture behind it, drifts
  silently" no longer holds), but the client still does not strict-validate a *minimal* search's
  items — for the flag-gating reason above, not for lack of a schema. The `vacancy-full` schema is
  vendored and ready for the (deferred) detail path.

**Documented in:** `hh/README.md` (*Vacancy search*, *HH API schemas*, *Vacancy objects: two
shapes*, install-step table 12a/14a), `hh/src/hh/vacancies.py`, `schemas.py`, `provision_extra.py`,
`search.py`, `client.py`; tests in `test_vacancies.py`, `test_schemas.py`, `test_provisioning.py`,
`test_client.py`. `docs/hhtracker` is a read-only subtree mirror (untouched by this repo). Version
bump `hh` 0.7.0 → 0.8.0 (a feature). No contract or template touched.

---

## 2026-08-26 — telegram-bot speaks Russian to the owner, timestamps in Moscow time

**Context:** the bot is the owner's Telegram front-end and the owner reads it in Russian. Its
chat messages were English, and the few timestamps it surfaced (token expiry, last login) were
raw UTC ISO strings with fractional seconds — neither friendly nor local.

**Decisions:**

- **All user-facing chat prose is Russian; the literal vocabulary is not.** Commands (`/status`,
  `/login`, …), their parameters (`[email]`, the `all|unlinked|linked` scope keywords, `<code>`,
  `<text>`, `resume_id`), account emails, hh ids/URLs, and raw hh error strings stay verbatim —
  the owner types or hh owns them. Everything the owner only reads is translated. hh's state
  enums (`LOGGED_IN`, `ready`, resume `status`, the `awaiting` token) get Russian labels via
  small maps in `format.py` with the raw token as fallback, so an unmapped state still renders.
- **Timestamps render in Moscow time, 24-h, no fractional seconds** — `ДД.ММ.ГГГГ ЧЧ:ММ:СС МСК`.
  Moscow is a **fixed UTC+3** (Russia dropped DST in 2014), so `format.py` uses a fixed-offset
  `timezone`, not `zoneinfo` — correct, and with no `tzdata` dependency it renders identically on
  the Linux host and the Windows dev box. Work-experience spans are month-pinned CV dates, not
  instants, so they render as `ММ.ГГГГ` and are never timezone-shifted; an open end is
  "по настоящее время".
- **Still plain text, nicer by structure.** The no-Markdown/HTML rule holds (a stray character in
  an hh value must never break a message), so niceness comes from emoji glyphs, `·` separators,
  and blank-line grouping — never a parse mode. Parsing of timestamps/dates is tolerant: an
  unparseable value degrades to raw text rather than breaking the whole message.

---

## 2026-08-26 — services can reach a remote broker over TLS (`amqps://`), local stays the default

**Context:** the broker plane only ever built a plain `amqp://` URL to `[rabbitmq] host` (default
`127.0.0.1:5672`). A remote broker was reachable in theory (set `host`), but with no TLS the
credentials and traffic crossed the network in the clear — unusable for a broker off the box. A
sibling project (`vpsfleet`) already models the wanted shape: `amqps://user@host:5671/vhost` with
the password in a separate file and an optional private-CA cert.

**Decisions:**

- **Two knobs on the existing `[rabbitmq]` section, not a new `url` form.** `tls = true` selects
  `amqps://` and the TLS default port `5671`; `ca_cert` names a private/self-signed CA's PEM
  (unset ⇒ the system trust store, for a public CA). Chosen over a full `url =` field (the
  vpsfleet shape) so the project's parts-based, per-field percent-encoded construction and its
  tests stay intact, and `host`/`port`/`vhost`/`user` keep one meaning. The CA certificate is
  public, so its **path** lives in world-readable config; the broker password stays a secret.
- **Verification is on and non-negotiable when TLS is on.** The context comes from
  `ssl.create_default_context`, so the broker's certificate **and hostname** are verified —
  `host` must be the cert's domain, not an IP. Passing `ca_cert` as `cafile` *replaces* the
  system roots (the self-signed-CA intent); a missing CA file raises rather than silently
  falling back to no verification. Server verification only — no client cert (the
  username/password is the credential, rule 13).
- **One implementation, both paths.** `jobsearcher_service.broker` gains `build_ssl_context` and
  a tls-aware `amqp_url`; `connect_with_retries` and the install-time `brokerprovision.apply`/
  `_connect` thread the context through, and `brokerprovision.build_url`/`build_ssl_context`
  mirror the runtime for the install declare — so install connects over the very TLS the running
  service will. hh and telegram-bot pass `_ssl_context()` with no message-model change.
- **`install` asks how to connect, defaulting to local.** A fresh interactive install of a
  broker consumer is asked "connect to a remote broker?" (default no ⇒ the local example
  verbatim); a yes then asks protocol/host/port and, for TLS, an optional private-CA path.
  Every question — and any closed-stdin EOF — resolves to the local broker, so an unattended
  install never lands on half a remote address. A live config is never re-prompted (existing
  rule), so moving an installed host to a remote broker is a hand edit.
- **Hardened after a code review, in the same change.** Three defects the review caught before
  this shipped, each restoring a property already claimed above: (1) the "every EOF resolves to
  local" invariant was only *mostly* true — an EOF at the last prompt (the optional `ca_cert`)
  returned the `host`/`port`/`tls` already written, so `_fill_broker_connection` now gathers
  every answer first and edits `[rabbitmq]` only once they are all in hand. (2) "the TLS default
  port `5671`" only applied when `port` was **unset**, yet the shipped configs pinned
  `port = 5672`, so a hand-edit flipping only `tls = true` dialled `amqps://…:5672`; the example
  now leaves `port` blank and the URL builders derive `5671`/`5672` from `tls`. (3) A private-CA
  PEM readable only by root passed install (run as root) and then crash-looped the service (run
  as its own user) in `build_ssl_context`; install now verifies the service user can read
  `ca_cert` and refuses a root-only PEM with a `chmod 0444`/`chown` message instead of masking
  the failure.

## 2026-08-26 — install/update wrappers select a Python ≥3.12 instead of bare `python3`

**Context:** `./install` on a fresh RHEL/Rocky 9 host (`foolish-beige`) died with
`ModuleNotFoundError: No module named 'tomllib'` from `jobsearcher_service.contracts`. Root
cause: the wrappers ran `exec python3 install.py`, and RHEL/Rocky 9 ship **Python 3.9** as the
platform `python3`. `tomllib` is stdlib only from 3.11, and the toolchain also uses
`asyncio.timeout` (3.11+); every service declares `requires-python = ">=3.12"`. Fixing only the
`tomllib` import would not have helped — `ensure_venv` builds the venv from `sys.executable`, so a
3.9 `python3` would then produce a 3.9 venv that `pip` rejects against the `>=3.12` pins. The one
root cause is the interpreter, not the import.

**Decisions:**

- **The `install`/`update` bash wrappers pick the interpreter, and it must satisfy
  `requires-python` (>=3.12).** Each wrapper now tries `python3.15 … python3.12` then bare
  `python3`, version-gates each candidate (`sys.version_info >= (3, 12)`), and `exec`s the first
  that passes; if none does, it fails with an actionable message (`dnf install python3.12`)
  instead of an opaque import traceback. Because the venv is built from whichever interpreter
  runs `install.py`, selecting ≥3.12 here also guarantees a ≥3.12 venv — one fix closes both
  gaps. Chosen over backporting the tooling to 3.9 (which would mean giving up `tomllib` +
  `asyncio.timeout` and dropping `requires-python`) and over vendoring a `tomli` fallback (a
  third-party dep the install path has no venv to provide, and it would still leave the 3.9-venv
  break). The selection lives in bash on purpose: it is the only layer that runs *before* Python
  imports anything, so a 3.9 import can never pre-empt the check.
- **RHEL/Rocky 9 keep bare `python3` at 3.9 even after `dnf install python3.12`.** So the wrapper
  prefers the *versioned* `python3.NN` names and only falls back to `python3`; an admin need not
  repoint the platform symlink. `hh/README.md`'s prerequisites row and its verify command, and the
  `docs/CONVENTIONS.md` layout note, were corrected to say "a `python3.12+` interpreter" rather
  than the bare `python3`.
- **Applied to the source of truth, not just the live services.** The `skeleton/install.tmpl` and
  `skeleton/update.tmpl` carry the same selector, so every future `new-service` inherits it; the
  two existing consumers (`hh`, `telegram-bot`) were fixed in place.

## 2026-08-26 — install/update wrappers ship executable in git, and the scaffold enforces it

**Context:** `telegram-bot/install` and `telegram-bot/update` had been committed `100644`.
The bash wrappers are the admin's entry point (`sudo ./install`), so after a `git pull` on
the Linux host they must be runnable. The root cause is Windows-specific: the owner's dev box
has git's `core.filemode` **off**, so the filesystem `chmod` that `new-service` already applied
never reached git's index — every service scaffolded on that box would repeat the bug.

**Decisions:**

- **Wrappers are committed executable in git (mode `100755`), not merely `chmod`-ed.** The
  durable bit lives in git's index; a filesystem exec bit is dropped at commit when
  `core.filemode` is off. Fixed the two `telegram-bot` wrappers with
  `git update-index --chmod=+x` (mode-only change; blob unchanged). Codified as CLAUDE.md
  rule 6.c and reinforced in `docs/CONVENTIONS.md` §1 (the convention already existed there;
  it simply had not been enforced).
- **`new-service` sets the git index bit itself, not just the filesystem bit.** The scaffold
  generator now runs `git add --chmod=+x` on the wrappers it stamps (best-effort: silently
  skipped when git is absent or the destination is not a work tree, e.g. a test's temp dir).
  A regression test scaffolds into a repo with `core.filemode=false` and asserts the wrappers
  land `100755` while `install.py` stays `100644` (the `.py` files are invoked *through* the
  wrapper, so only the bash entry points carry the bit).

## 2026-08-25 — telegram-bot review fixes: durability across a restart, and shared broker plumbing

**Context:** a review of the new `telegram-bot` service (the entry below) found that its two
durable queues — `telegram-bot.solutions` / `.replies` — could silently lose their backlog on
every restart, plus a cluster of state-machine, parsing, and reuse defects. Recorded because each
fix is a rule an implementer would otherwise re-litigate.

**Decisions:**

- **A broker consumer connects its downstream before it subscribes.** The bot's broker now splits
  `start()` (connect + declare the exchange/queues — the *publish* side is up) from
  `begin_consuming()`, and the service connects the Telegram client *between* them. A durable
  backlog RabbitMQ redelivers the instant we subscribe must reach a live messenger, never a
  not-yet-connected (`None`) client. Ordering is: declare → connect client → consume.

- **A handler failure rejects the delivery; it never acks.** `_on_message` acks only a cleanly
  handled (or unroutable) event. A handler exception rejects — **requeue on first delivery**
  (a transient send failure is retried), **drop once already redelivered** (a poison event cannot
  hot-loop). Acking a failed handler is what silently discarded a durable solver ask; the queue's
  durability existed precisely to survive that.

- **Shutdown drains in-flight handlers before tearing down.** After `stop_consuming` (no new
  deliveries) the service `drain()`s the handlers already running, so an event mid-send finishes
  against a live client + channel rather than a disconnected client / closed channel.

- **Generic AMQP plumbing lives once, in `jobsearcher_service.broker`.** URL-building, the
  `connect_robust`-with-retries loop, the wire envelope, payload decode, and password redaction
  were byte-identical in hh and telegram-bot. The **second** consumer is the point at which they
  move to the shared runtime — so envelope schema, reconnect policy and redaction cannot drift
  between services. Each service's `broker.py` keeps only its own message model (what it consumes
  and dispatches). `Config.getint_list` was hoisted the same way (two copies of an id-list parser).

- **The code/captcha value↔account split is profile-aware, and lives in the coordinator.** The
  transport (`telegram.py`) forwards raw tokens; the coordinator — the only holder of the
  configured-profile list — picks the account selector as *whichever token is a configured
  profile*. The old "any token with an `@` is the email" rule (which the transport could not
  avoid, lacking the list) mis-read a captcha like `AB@7Q` as the account and swallowed it.

---

## 2026-08-25 — telegram-bot is built: the solver, and hh's control front-end

**Context:** hh has parked its logins on `event.hh.solution_required` since 2026-08-24 with no
solver on the other end (an admin answered by hand). This builds that solver — the greenfield
`telegram-bot` service (rule 12, from `template-service-boilerplate`) — and, per owner direction,
extends it past the solver role into a full hh control front-end (login/logout/status/resume &
experience listing). A broker-only worker; no HTTP surface, no database.

**Decisions:**

- **One bot, two roles.** telegram-bot fronts the owner over Telegram for a service's OTP/captcha
  (showing the captcha **image** hh embeds in the event, never an hh.ru link) *and* drives hh with
  `/login` `/logout` `/status` `/resumes` `/experience`. This broadens the previously
  documented solver-only role; the docs (`ARCHITECTURE.md`, this service's README) are updated to
  match. Only Telegram user ids in `[telegram] allowed_user_ids` are obeyed — the bot drives a
  real hh.ru account.

- **Contract `0.2.0 → 0.3.0` (MINOR), and hh moves to `^0.3`.** Status and the query responses
  need event consumption that did not exist, so the bot gains two owned queues:
  `telegram-bot.status` (binds `event.hh.heartbeat`, capped at the **latest** beat via
  `x-max-length = 1` + `x-overflow = "drop-head"`, so `/status` never drains a backlog) and
  `telegram-bot.replies` (`event.hh.resumes` / `experience` correlated by `request_id`, plus
  `login_failed`). The existing `telegram-bot.solutions` is untouched, so the change is
  non-breaking for hh — but a new queue *is* a topology change, so it is a MINOR bump under `0.y`
  (per the contract's own versioning rule), and hh's `contracts.toml` constraint moves `^0.2` →
  `^0.3` (hh's own topology and code are unchanged; a re-vendor + restart is all it needs).

- **The experience "URL" is constructed bot-side.** hh.ru has no per-experience public URL and
  the contract carries none, so the bot builds `https://hh.ru/profile/edit/experience/<id>` from
  the experience id (`[hh] experience_url_template`) and shows, alongside it, the resume(s) each
  experience is tied to (`record.resume_ids`). No hh or contract change for the URL.

- **`api-hash` is a secret, not config.** Telethon's `api_hash` is an app credential and config is
  world-readable (rule 11b), so it lives in `/etc/jobsearcher/telegram-bot.api-hash` (0400) — a
  deliberate deviation from the `CONTRACTS.md` note that put `api_id`/`api_hash` in the INI. Only
  `api_id` (a public-ish number) stays in the INI. Secrets: `bot-token`, `api-hash`,
  `broker-password`.

- **In-memory correlation, no database (v0.1).** Pending prompts, pending query correlations, and
  the latest heartbeat live in the process. A restart drops them — hh re-publishes a
  `solution_required` on its own retry/backoff, and the owner can re-issue a command — which is
  cheaper than a schema and a Postgres account for state that is inherently ephemeral.

---

## 2026-08-25 — review fixes: no topology mirrored in code, a narrower heal, a cookie-isolated captcha

**Context:** a full review of the multi-account/heartbeat change (the 2026-08-24 entry below)
found a set of defects that share three roots. Recorded because each fix is a rule an
implementer would otherwise re-litigate.

**Decisions:**

- **A consumer mirrors no part of the queue-broker contract in code.** Not the queue name, its
  bindings, the 30-day `x-expires`, nor any routing key. `broker.py` had all of them as
  fallbacks "used if the vendored copy is absent", which meant a host whose vendor step never
  ran booted on the copy — and the moment the contract's `x-expires` changed, install declared
  the new value while every start declared the old one, so `ensure_topology` deleted and
  recreated `hh.commands` on every boot, dropping whatever was queued. A missing or malformed
  vendored contract is now an error (rule 10: check and fail clearly), and
  `brokerprovision.read_topology` is the one place that parses the file.

- **The self-heal is narrow, and never silent.** It deletes only the queue whose declare
  actually failed (it used to delete every queue the service owns, on any precondition
  failure), retries once per queue, and logs `broker_queue_healed`. An **exchange** mismatch is
  reported as an error instead of healed: deleting queues cannot reconcile a changed
  `type`/`durable`, so healing there destroyed the service's queued commands on every restart
  and still failed. Healing drops data, and it runs on every start, so it cannot be a step an
  operator has to infer.

- **The heartbeat carries no `captcha_url`, and survives the outage it reports.** It is a
  fire-and-forget broadcast any service may bind, and that column holds a live hh.ru link
  carrying the anti-fraud `?state=` token — the same value `apilog` exists to keep out of
  journald. `awaiting` reports an outstanding captcha without handing out the gate, and the
  column is now actively cleared when a login parks. The payload is also built service-fields
  first: reading the per-account half first meant a Postgres outage raised out of the build and
  skipped the beat, so `db_reachable` could never once carry `false` and the monitor saw
  silence — indistinguishable from a dead service.

- **The captcha web-view is one cookie-isolated session per challenge, fetched lazily, and a
  rejection is recognised.** The challenge key is minted against that session's cookies and the
  answer submitted under them, with an unbounded human wait in between, so a single shared
  session let one account's challenge overwrite another's. It is fetched only when a solver is
  really about to be asked, because each key maps to exactly one image (captcha-flow §5/§6) —
  minting one and then answering from an already-stashed reply could only be rejected. And a
  wrong answer redirects with a `302` exactly as a right one does, so success is read from the
  `Location` (the `hhios://` backurl), not the status; the documented `backurl`/`failurl`/
  `session_language` params are sent, and DDoS-Guard responses are caught by status and
  content type rather than surfacing as a bare exception name.

- **Aggregate behaviour belongs to the account coordinator.** Every anti-fraud gate in
  `AuthManager` is keyed to one row, so nothing bounded N accounts acting at once: startup
  logins are now paced (`_LOGIN_STAGGER`), reconciles run concurrently and independently (four
  slow accounts serially exceeded systemd's 90 s `Type=notify` start timeout, and one failure
  aborted the rest), and the search loop and heartbeat are service-level tasks that run — on
  the application token — even with no account configured.

- **Only an answer that arrived *early* starts a login.** `deliver()` now reports
  delivered/stashed/rejected instead of a bool. `command.hh.login` is the ungated manual path,
  so treating a *rejected* answer as "nothing was waiting" let a RabbitMQ redelivery wipe the
  backoff and email the account a fresh OTP, and let an answer landing after a logout restart a
  login the user had just ended.

- **Every parked request that stops mattering is retracted.** `event.hh.solution_cancelled`
  now fires on `logout`, on a login that gave up, and on `shutdown` — for which the service
  stops *consuming* before it drains, keeping the publish side alive long enough to say so.
  A login that gives up also leaves `AWAITING_*`, so the heartbeat stops reporting a human task
  that no longer exists.

---

## 2026-08-24 — hh goes multi-account; queues get a 30-day TTL + startup ensure; a request_id correlation; telegram-bot is the solver

**Context:** finishing hh's broker side pulled in four decisions that touch the shared
contract and the boilerplate, so they are recorded together.

**Decisions:**

- **hh is multi-account, keyed by account email.** hh manages several hh.ru accounts,
  pre-provisioned in `[hh] accounts` (comma-separated emails; the build-bound `app-token`
  is shared, and passwordless email-OTP means there is no per-account password). Each is an
  independent `AuthManager` (its own session/tokens/state, one `hh_account` row — already
  keyed by email). **Every** command carries a `profile` (= email); the broker routes it to
  that account's manager. This is a breaking change to the existing login/logout/submit_code/
  captcha_solution payloads → `contract-queue-broker` **0.1.x → 0.2.0** (under 0.y, MINOR is
  the breaking axis), and hh's caret moved to `^0.2`. The legacy single `[hh] account_email`
  is still accepted as a one-email fallback so an un-migrated host keeps working.

- **Every queue carries a 30-day `x-expires`, and services ensure their queues on every
  start.** A queue unused for a month (a decommissioned/renamed service) is auto-deleted by
  the broker, so the topology never accumulates dead queues and no admin cleanup is needed —
  keeping broker authorization/maintenance as simple as rule 13 already demands. Beyond the
  install-time provisioning, a consumer (re)declares its owned queues idempotently and
  **silently on every start** via the shared `jobsearcher_service.brokerprovision.ensure_topology`,
  which heals a queue whose arguments drifted (delete + redeclare — the `hh.commands` queue
  predates `x-expires`, so its first post-upgrade start recreates it once). Landed in rule 13,
  `docs/CONVENTIONS.md`, the boilerplate `brokerprovision.py`, and the contract.

- **Request→response correlation is a `request_id` in the payload — there is no AMQP RPC.**
  hh's new query commands (`get_resumes`, `get_experience`) carry an optional caller
  `request_id`; the matching response event (`event.hh.resumes` / `event.hh.experience`)
  echoes it. `get_experience` filters the profile's experience items by CV linkage
  (`scope` = `linked` (needs `resume_id`) | `unlinked` | `all`) client-side — hh.ru has no
  server-side filter. The same `request_id` ties a solution answer to its request.

- **telegram-bot is the OTP/captcha solver, and hh delivers the captcha image itself.** hh keeps
  publishing `event.hh.solution_required` (now with `profile` + `request_id`); the greenfield
  **telegram-bot** service (the same one proposed in `docs/ARCHITECTURE.md` — one name everywhere,
  rule 3) owns `telegram-bot.solutions` (bound `event.*.solution_required` /
  `event.*.solution_cancelled`, so it solves for any service), fronts the owner over Telegram, and
  replies on hh's command plane (`command.hh.submit_code` / `command.hh.captcha_solution`, echoing
  `request_id`). hh emits `event.hh.solution_cancelled` when a parked request is superseded (a
  logout), so telegram-bot drops its prompt.

- **The captcha image travels in the event, not as an hh.ru link.** For a captcha, hh fetches the
  challenge image itself (best-effort against HH's web-view flow — which is DDoS-Guard-fronted, so
  it may not always get through) and embeds it in the `solution_required` context as
  `{image_b64, image_media_type}` (or `{image_error}` on failure) — never `captcha_url`. So the
  telegram-bot user never opens an hh.ru captcha resource from their own device. The user returns
  the **deciphered text** in `command.hh.captcha_solution {profile, text?, request_id?}`, which hh
  submits to HH itself; a `captcha_solution` with no `text` keeps the legacy "solved externally,
  just resume" meaning.

## 2026-08-22 — `update` merges the live config instead of asking the admin to

**Context:** since 2026-07-09, a template upgrade that added config keys wrote a
`/etc/jobsearcher/<service>.ini.new` sibling and left the live file untouched, for the admin
to merge by hand. In practice nobody merges it. Deploying `hh v0.5.0` printed
`NOTE: config template adds hh.api_deep_log, hh.api_deep_log_keep, hh.api_log_body_limit,
hh.api_log_errors, hh.api_log_verbose` on run after run: the same five keys, the same NOTE,
a `.new` nobody opened, and a live config that no longer described what the service could do.
A drift signal that repeats forever is not a signal.

Keeping the live file pristine was protecting the wrong thing. What must never be touched is
an admin's **value**; the **set of keys** is the template's to own.

**Decisions:**

- **`update` merges into `/etc/jobsearcher/<service>.ini`.** Every key the example carries and
  the host file lacks is appended to its section, **with the comment block that documents it**
  and in the example's own order. The comments are not decoration: a bare `api_deep_log = false`
  appearing in a host file tells the admin nothing about what it does or what leaving it on
  costs, and the example is mostly explanation precisely because those knobs need it.
- **No value is ever changed.** For any key both files carry, the host is the source of truth.
  This is the property that makes rewriting a host-owned file acceptable at all.
- **A key the example no longer carries gets one comment, and nothing else** —
  `# [update] not in config.example.ini -- retired by the template, or a local override`. It is
  not commented out and not removed, because the provisioner *cannot distinguish* a retired key
  from an undocumented override an admin added deliberately, and disabling the latter would
  break a running host in order to tidy a file. The marker is **reconciled, not accumulated**:
  each run strips its own markers and re-inserts them for the keys that are orphans *now*.
  Insert-once-and-never-retract looked idempotent but recorded run history instead of current
  state — a key the example later regained would keep a comment claiming the template had
  retired it, with no run able to clear it, until an admin deleted a key the template carries.
- **`<service>.ini.bak` holds the pre-merge file** (`0444`), byte for byte, overwritten each
  merge. The useful question after an update is "what did this run change?", which
  `diff hh.ini.bak hh.ini` answers exactly; a pile of timestamped copies of a world-readable
  file answers nothing git and the journal do not answer better. Byte-for-byte is why the merge
  reads and writes with `newline=""` and **preserves the live file's own line endings** rather
  than normalising them: a CRLF host file against an LF rewrite makes that `diff` report every
  line as replaced. (Fresh installs still write the LF example verbatim — repo files are
  LF-only — which is what `newline=""` protects on a Windows dev box.)
- **An addition counts as a change for the restart decision; a bare annotation does not.** A
  new key may carry an example default that differs from the code's built-in fallback, so the
  service must come up on the merged file. Restarting a healthy service because a comment was
  added is churn. And because the reconcile happens first while the restart happens last,
  **the reason is persisted** to `/var/lib/jobsearcher/<service>/.pending-restart`: any step in
  between (hook, broker) can abort the run, and every step being idempotent means the retry
  would otherwise find nothing to do and report "no restart needed" over a service still on the
  old config. The next run re-arms the reasons and deletes the file once it has restarted.
- **The merge is gated by `configparser` itself, and falls back rather than guessing.** Text
  surgery is what keeps comments and ordering, but the file is also read by `configparser` —
  by the drift diff, and by the running service. The two used to disagree about what a section
  header is (`[http]  ; note` is one; `[Service]` and `[service]` are two sections; a bracketed
  line inside a multi-line value is not one) and about what a key is (`key: value` is one).
  Each disagreement wrote something: a duplicated option that stopped the file parsing, a key
  spliced into the middle of someone's value, an addition dropped with no log line. So the
  scanner now reuses `configparser`'s own `SECTCRE`/`OPTCRE` and mirrors its indentation rule
  — and, because "reuses the same patterns" is an argument rather than a guarantee, the merged
  text is **re-parsed and compared before a byte is written**: every value the old file
  resolved must still resolve to the same string, nothing may be lost, and nothing may appear
  that was not one of the requested additions. Anything that fails falls back to `.new`.
- **Four kinds of addition are skipped, each named in the output.** One the live file already
  inherits from `[DEFAULT]` (appending it would override the admin's default with the
  example's — a silent value change); one the live file has **commented out** (that is how a
  key is disabled, and re-enabling it is the admin's call); one the example leaves blank that
  install would have *asked* for (a present-but-empty key is the empty string, where a missing
  one takes the code's fallback — exactly the keys no default can be right for); and one with
  no line of its own to copy.
- **`<service>.ini.new` is the fallback for everything the merge will not touch:** a live
  config that will not parse *or decode* (a hand edit over a non-UTF-8 session is a
  `UnicodeDecodeError`, i.e. a `ValueError`, which is easy to leave out of a handler and which
  surfaces as a traceback mid-run), one that is a **symlink** — replacing it destroys the link
  and retargets the `chmod`, the same exposure `_write_secret`'s `O_NOFOLLOW` refuses — and a
  merge that fails the gate above.
- **The config file is `--config PATH` when given.** It was read from `<config-dir>/<service>.ini`
  while the broker step and the migrations honoured `--config`; harmless when the step only
  dropped a `.new`, destructive now that it rewrites and restarts.

**Rejected:** commenting out or deleting orphaned keys (breaks deliberate local overrides, and
the provisioner has no way to tell them apart); a service-declared deprecation list (precise,
but it makes every service maintain a list to get a comment, and the comment is honest without
one); merging values as well as keys (the admin's edits are the entire reason the file is
host-owned); a full `configparser` round-trip instead of text surgery (correct by construction,
but it discards every comment in the file — and the comments are most of what the example is).

**Consequences:** an admin's first `./update` after this lands rewrites their config once and
records restart reason `config`; `diff <service>.ini.bak <service>.ini` shows precisely what
happened. `hh`'s five diagnostics keys stop being a permanent NOTE and become documented knobs
in the live file. Services need no change — the merge is entirely in the shared provisioner.
A host whose config the merge will not touch is not stuck: it warns on every run, names the
reason, and leaves `.new` to merge by hand.

**Documented in:** CONVENTIONS §3 (the config and gate bullets, and the restart-persistence
paragraph) and §4 (the `.ini.bak` and `.pending-restart` rows), `provision.py` (`_merge_config`,
`_merge_candidates`, the INI-surgery header comment, `_ini_scan`/`_ini_keyset`/`_ini_merge_error`,
`_pending_path`), `hh/README.md` (install-step rows 6 and 6a, the update runbook, the
restart-trigger list, `--config`), both `config.example.ini` headers; template `VERSION` → MINOR.

---

## 2026-08-22 — `update` re-execs itself under the code it just pulled

**Context:** deploying `hh v0.5.0` surfaced a defect in the shared provisioner, not in the
service. `update.py` imports `jobsearcher_service.provision` **and** the service's
`provision_extra` at module load, but `git_pull()` is the first step *inside*
`Provisioner.run()`. So a `./update` that pulled new code then reconciled the host with the
provisioner and the service hook from **before** the pull. Concretely: the run that pulled
`hh v0.5.0` brought a new post-provision step creating `/var/log/jobsearcher/hh`, never ran
it, and printed `update complete`. The path existed anyway only by luck — `install_unit()`
reads the unit file from disk *after* the pull, so the new `LogsDirectory=` was installed and
the trailing restart made systemd create it.

The dangerous part is not the missing directory; it is that **the first `./update` after any
change to install tooling silently ran the old tooling and reported success**. That breaks
rule 7 ("`update.py` pulls from git itself, *then* idempotently reconciles everything to the
required updated state") for every service, since the skeleton generates the same
import-then-pull shape.

**Decisions:**

- `Provisioner.run("update")` **re-execs the process** immediately after `git_pull()`, when
  and only when the pull advanced `HEAD`. `update.py` puts
  `template-service-boilerplate/src` on `sys.path` before importing, so the re-exec'd
  interpreter re-reads the pulled `update.py`, `provision.py` **and** `provision_extra.py` —
  one seam fixes all three.
- The seam sits at `git_pull()` because that is step 1 of `run()`: nothing has touched the
  host yet, so there is no partial state to lose. `os.execv`, not a subprocess, so the
  admin's terminal, stdin (the secret prompts come later) and exit code stay attached to the
  one command they typed.
- The child carries an internal `--pulled` (`argparse.SUPPRESS`, never typed by hand). It
  **skips the pull** and **seeds `_changes` with `"code"`**: without that seeding its own
  pull would find nothing to record, `_restart_if_needed` would decide nothing changed, and
  the update would end without restarting the service it just upgraded.
- Two independent loop guards: the `--pulled` flag, and the fact that a second pull cannot
  advance `HEAD` again — so `"code"` would be absent from `_changes` and the re-exec would
  return anyway.
- A failed `os.execv` (`OSError`) **warns and carries on** rather than aborting: a stale
  reconcile beats no reconcile, but the line says so, because everything after it is about
  to run pre-pull logic while reporting success.
- No re-exec on `--dry-run` (a dry-run pull never advances `HEAD`, and a `--dry-run` that
  silently exec's is a nasty surprise) and none on `install` (it does not pull).

**Rejected:**

- **Pull in the bash wrapper**, then pass `--no-pull`. Duplicates git logic — including
  `--ff-only` failure handling and the `HEAD`-advanced detection that drives the restart —
  into every service's four-line wrapper.
- **Import `provision_extra` lazily** inside `_run_post_provision`. Fixes only the service
  hook; a new *step* added to `provision.py` itself stays exactly as stale.
- **Document "run it twice."** The failure is silent and reports success, which is precisely
  what makes it dangerous.

**Consequences:** the first `./update` that pulls *this* commit is still one-behind — it
carries the pre-fix provisioner — so the seam goes live on the run after. From then on a
pulling update prints one `-> re-run with the pulled code: …` line and everything below it
is the pulled tooling. `template-service-boilerplate` bumps PATCH; no service changes.

**Documented in:** `docs/CONVENTIONS.md` §3 (the `update.py` step list),
`template-service-boilerplate/src/jobsearcher_service/provision.py`
(`_reexec_after_pull`), `template-service-boilerplate/tests/test_provision.py`.

---

## 2026-08-21 — HH API failures are logged in two tiers; journald stays token-free

**Context:** HH's API is private and undocumented, tracked only through captures in
`docs/hhtracker`. When it changed under us there was almost nothing to go on: `HhApiClient`
took no logger and emitted **zero** lines, `log.debug` had no call sites anywhere in the
service (so `log_level = DEBUG` changed nothing), no response body was ever logged, a non-JSON
2xx was silently accepted, and a transport failure landed in `search.py`'s bare
`except Exception` — the one log line in the service with no `event` name. A failing call
reported `{status, error_value, error_type, request_id}` and nothing else. Owner directive:
add logging we can debug the API implementation from.

**Decisions:**

- **Two tiers, because the useful thing to log and the safe thing to log are not the same.**
  Tier 1 is the existing journald stream: on by default for failures, always redacted. Tier 2
  is an opt-in raw capture file. `call_id` appears in both, so a journald warning points at the
  exact record in the file.
- **Tier 1 emits `api_error`, `api_bad_body`, `api_bad_shape`, `api_transport_error` at
  WARNING and `api_call` at DEBUG**, all from the single seam `client._request`. It carries the
  redacted response body, HH's human-readable `description` (previously never surfaced), the
  endpoint, the elapsed time, and `token_kind` — which credential tier the call used.
  `HhApiError.diagnostics()` gains `endpoint` and `call_id`, which upgrades all eight existing
  failure log lines from one place.
- **Redaction is three mechanisms, not one.** A key denylist over error bodies; a value
  *allowlist* over success bodies (the 200 of `POST /token` **is** the token set, so a denylist
  there is one HH field rename away from writing a live refresh token to the journal); and
  **echo scrubbing** — the exact credentials a request sent are stripped from its response
  wherever they appear. The third exists because `POST /token` has **no vendored 4xx schema at
  all** and every vendored error schema sets `additionalProperties: true`: "the error body
  carries no secrets" is an observation from captures, never a contract. A `403
  captcha_required` body already disproves the naive version — `captcha_url` carries the
  anti-fraud `?state=` token.
- **Secrets appear as fingerprints, not blanks:** `<sha256:ab12cd34ef56 len=812>`, stable
  across processes, so an operator can answer *did the refresh token rotate?* and *is the token
  I sent the one I stored?* without the value being written. **Values under 16 characters are
  never hashed** — a 48-bit prefix of a 4-digit OTP is brute-forceable in microseconds, which
  would make the "redaction" reversible. Short secrets are echo-scrubbed at word boundaries:
  enough to catch HH quoting a code back in a sentence, not enough to rewrite the digits inside
  an unrelated identifier.
- **Tier 2 writes the raw, unredacted exchange to `/var/log/jobsearcher/hh/api-<ts>.jsonl`**
  (`0600`, service-owned, `0700` directory, via systemd `LogsDirectory=` plus the service's own
  `install.py`). Off by default; armed by `[hh] api_deep_log = true` and a **restart** — the
  config is read at startup and there is no reload path (see *Not doing*). One file per run,
  `api_deep_log_keep` past runs retained. It never blocks the loop (bounded queue, writer task
  in an executor) and never kills the service (any failure disables the sink after one
  `deep_log_error`).
- **This is an explicit, scoped carve-out from the 2026-07-18 invariant "tokens are never
  logged."** It is scoped to a `0600` file owned by the service user on a host whose
  `hh_account` table already stores those same tokens in plaintext — so it moves no trust
  boundary. *The invariant remains absolute for journald*, which is the sink readable beyond
  the service user and shipped off-box, and which the tier-1 redaction exists to protect. A
  regression test pins both halves: the raw token present in the file, absent from the journal.
- **Unclassified 4xx now validate against the generic `common.error` envelope**, which finally
  gives that vendored schema a code path. **5xx and 429 deliberately do not**: no body for
  either is captured anywhere in `docs/hhtracker`, and HH's edge/WAF does not speak the
  applicant-API envelope, so validating them would emit `schema_mismatch` on every outage —
  precisely the guaranteed false alarm `_select_error_schema` already argues trains a reader to
  ignore the one signal §9 exists to raise.
- **`schema_mismatch` gains `schema_path`, `error_count`, and — for a `required` failure — the
  missing property `names`.** The narrowed rule replacing "never log the body" is *never log a
  **value***: names, JSON paths, schema paths and counts are keys, not values. The pinned key
  set in `test_schemas.py` is updated deliberately, and stays pinned.
- **`/var/log/jobsearcher/<service>/` is a new host-layout convention** (`docs/CONVENTIONS.md`
  §4), explicitly the exception path: a service earns one only for output journald cannot hold.
  Structured service logging stays on stdout.

**Not doing, deliberately:**

- **No `HhTransportError`.** `HhError` is caught by name nowhere in `src/hh/`, so a new
  subclass would land in exactly the same three `except Exception` clauses that catch the raw
  `aiohttp.ClientError` today — provably zero behaviour change, while adding a public type
  someone will later mis-catch with `except HhApiError`. Making it an `HhApiError` subclass
  instead *would* change behaviour: a network blip during login would start firing
  `publish_login_failed` and `_arm_login_backoff()`. The exception is re-raised unchanged and
  `api_transport_error` names the endpoint instead.
- **No SIGHUP / `ExecReload=`.** Owner's choice. `systemctl reload hh` fails today — the unit
  has no `ExecReload=` and the shared runner traps only SIGTERM/SIGINT — so a live toggle would
  be a template-wide feature every service inherits (rule 12). Restart is the documented verb.
- **No size cap on the active capture file.** Owner's choice: `api_deep_log_keep` bounds past
  runs, the active file is unbounded. The mitigations are that the sink is off by default,
  needs a restart to arm, announces its path on open, and the README runbook ends with "turn it
  off". If it ever bites, an `api_deep_log_max_bytes` key rotating the active file is the fix.
- **No shared `redact()` in `jobsearcher_service`.** `broker.py` and `brokerprovision.py` hold
  AMQP-URL-userinfo strippers with a different job; merging them with a body-walker gives one
  utility that does neither well. Revisit when a third service needs body redaction.
- **No hand-authored `/vacancies` JSON Schema.** `auth-flow-spec` covers auth only, and a
  ~90-field vacancy schema with no capture behind it would drift silently. The client declares
  the three envelope keys `docs/hhtracker/hh-api-docs/vacancy-search.md` pins instead, and
  `api_bad_shape` reports what actually arrived.

**Observed, not fixed:** `auth.py`'s `ensure_logged_in` ladder catches `SolutionRequired`,
`AuthBlocked` and `HhApiError` but **not** transport errors — so a network blip mid-login
escapes without arming `_arm_login_backoff()`, and the next search cycle retries immediately
and spends another OTP email. Found while tracing the transport path. It is a login-pacing bug
needing its own test, and folding it into a logging change would have buried it in the diff.

**Documented in:** `hh/README.md` (*Diagnosing an API problem*), `hh/config.example.ini`,
`docs/CONVENTIONS.md` §4, `hh/src/hh/apilog.py`, `hh/src/hh/deeplog.py`, `hh/hh.service`,
plus the version bump `hh` 0.4.1 → 0.5.0 (a feature). `template-service-boilerplate` is
untouched: the log directory is provisioned by the one service that needs it.

---

## 2026-08-21 — A version number lives in `VERSION`, and nowhere else

**Context:** the owner spotted headings of the shape `## What it does (v0.3)` and asked for
them gone: a bump updates `VERSION`, it cannot update prose, so every restated version is
wrong from the next commit onward and no test or install step notices. A sweep of the whole
repo found the rot is small but real — and, in two places, already load-bearing:

- Four headings/status cells still said `v0.3` / `(v0.1)` (`hh/README.md`, root `README.md`,
  `docs/ARCHITECTURE.md` twice, `contract-queue-broker/README.md`) while `hh` was at 0.4.0.
- `hh/README.md` claimed every command and event hh uses "already exists in
  `contract-queue-broker` 0.1.0" — **false**: `event.hh.login_failed` was added in **0.1.1**
  (see the 2026-08-19 entry below, which records that exact bump). Written when it was true,
  never revisited.
- `contract-queue-broker/topology.toml` carried a top-level `version = "0.1.1"` duplicating
  the sibling `VERSION`. **No code reads it** — `brokerprovision.load_topology` and hh's
  `_load_topology` consume only `[broker]`, `[exchange]` and `[queues.*]`; the authoritative
  read is `provision.py` opening `contract-queue-broker/VERSION` to check each consumer's
  `contracts.toml` caret. The two files were in sync by hand alone.

**Decision (owner-set):** **CLAUDE.md rule 9 gains a clause** — never restate a current
version outside its `VERSION` file. Not a heading, not a status column, not a docstring, not a
second key in a TOML file. Outside `VERSION` a version number is allowed **only** as a SemVer
**constraint** (`^0.1`, `>=3.9`), a **dated entry in this log**, **migration guidance** tied to
a named release, or an **upstream/external** version this project does not own (an HH app
build, a spec revision). Prose that needs the current value points at `VERSION`.
`docs/CONVENTIONS.md` §2 states the same rule where the versioning contract already lives.

**Deliberately kept:** every SemVer constraint and dependency pin; every dated entry in this
file and in `template-service-boilerplate/docs/CODE-REVIEW-2026-07-09.md`; the two explicitly
past-tense narratives in `hh/src/hh/auth.py` ("as v0.2 did", "as v0.3 did before the review"),
which record history and so cannot rot; `skeleton/VERSION.tmpl`'s `0.1.0`, which is the seed
every new service starts at, not a mirror of the template's own version; the upstream
`auth-flow-spec` citation in `hh/README.md`, which is guarded by the `^0.2` install gate; and
all of `docs/hhtracker`, a git-subtree mirror this repo must not edit — it has the same disease
upstream (`resume-flow-spec/flow.json` says 0.1.0 against a `VERSION` of 0.1.1), inert because
nothing here reads that spec.

**Consequences:** `/version` was already correct — it reads the `VERSION` file at startup
(`jobsearcher_service/version.py`), so no endpoint or test asserts a hardcoded value and
nothing breaks on a bump. Three services touched ⇒ `hh` 0.4.0 → 0.4.1,
`template-service-boilerplate` 0.5.0 → 0.5.1, `contract-queue-broker` 0.1.1 → 0.1.2 (all
PATCH — removing a key nothing reads breaks no consumer, and MINOR is the breaking axis below
1.0 per `CONTRACTS.md` §0). The contract bump makes consumers re-vendor and restart on their
next `update`, which is the normal path.

---

## 2026-08-21 — Install asks for secrets; datastore accounts are a host prerequisite

**Context:** `hh`'s install was correct but front-loaded: before the first run an admin had to
create `/etc/jobsearcher`, `printf` three secret values into files, export three RabbitMQ admin
env vars, edit `hh.ini`, and finally `systemctl start`. Two of those steps put secrets through
the shell — into its history, and (for the broker admin password) into a process's argv. The
owner's directive: prompt for secrets as passwords, invisible to the terminal and its history,
and automate everything else — ideally `git clone` plus one command.

A first pass went further than the owner wanted, having install create hh's PostgreSQL role and
database and its RabbitMQ vhost and user, generating both passwords. The owner corrected the
boundary before it was committed, and that correction is the substance of this entry.

**Decisions (owner-set):**
- **Datastore accounts are a host prerequisite — new rule 11d.** Every service's PostgreSQL
  database and login user, and its RabbitMQ vhost and user, **already exist** before the service
  is installed, each with a password set outside this repo. This holds for every service now and
  in future, so the boilerplate encodes it: `install.py`/`update.py` and any post-provision hook
  **never create, alter, or drop** those accounts and never set a password. No `CREATE ROLE`, no
  `rabbitmqctl add_user`, no management-API equivalent. The direct consequence is that **no
  installer in this project ever holds an administrator credential** for either daemon — so
  there is none to prompt for, export into a shell, or leak. Rule 13's provisioning bullet is
  rewritten to match.
- **What lives *inside* those accounts is ours, and is provisioned idempotently.** The schema
  (already: `dbmigration.py`) and now the **exchanges and queues** a service owns. The new
  `jobsearcher_service.brokerprovision` reads the vendored `contract-queue-broker` topology and
  declares the shared exchange plus every queue marked `owner = "<service>"`, with its bindings —
  connecting as the service's *own* user, which rule 13 already grants full permissions inside
  the vhost. It runs under the service venv (where `aio_pika` is), on every install and update.
  Declaring at install rather than at first start matters: a topic exchange silently drops a
  message with no bound queue, so a command sent to a service that has never yet run would
  otherwise vanish.
- **Missing secrets are asked for at the prompt, with echo off.** `Secret` specs replace the bare
  kind strings: each carries the text to prompt with and a hint about where the value comes from.
  The value is read via `getpass` from `/dev/tty` — never a command-line argument, never
  echoed — and written `0400` with `os.open` to a temp file that is then `os.replace`d into
  place, so it is never briefly world-readable, never follows a planted symlink, and is never
  left half-written. A `getpass` that cannot turn echo off refuses to read at all rather than
  take the value in plain sight. Asked **twice**, because a mistyped password only surfaces at
  the first connection. **A secret file holding a value is never re-read, re-prompted, or
  overwritten** — an *empty* one counts as missing (the residue of an interrupted write), and
  `--reset-secret <kind>` is the one explicit way to discard a value that is valid but wrong.
- **Install never invents a secret.** Generation was considered and dropped along with the
  account provisioning it depended on: every secret is a value that exists elsewhere already, and
  a generated password install cannot set on its account is simply a wrong password.
- **Two config keys are asked for, the rest keep their example values.** `ConfigValue` entries
  (for hh: `[hh] account_email`, `[search] text`) are asked only when install creates
  `<service>.ini`, and written in by line-level substitution so every comment in the example
  survives. The questions come **before** the file exists and it is written once, at the end: a
  config copied first and edited in place would, on any abort, leave a blank file that every
  later run treats as host-owned and never offers to fill. A live config is still never edited
  (the `.ini.new` drift mechanism is unchanged). _[Superseded 2026-08-22 — `update` now merges
  keys into the live config. `ConfigValue` keys are still never re-prompted, and one the example
  leaves blank is deliberately **not** merged: a present-but-empty key reads as "the answer is
  nothing" where a missing one takes the code's fallback.]_
- **Interactive install offers to start the unit.** The automatic contract is unchanged —
  `install` still never starts a service on its own — but with a terminal it asks.
- **`--non-interactive`, and any run without a terminal, keeps the strict contract:** a missing
  secret is a clear failure naming the file, and a fresh config is copied verbatim with a note
  listing what still needs an editor. Cron and CI behave exactly as before.
- **A prompt with nobody behind it is a failure, never an answer.** Adding prompts to a root
  script that also runs over ssh and under `sudo` made EOF a real input, so each prompt states
  what it means: a secret gives up (both the value and its confirmation), a required config
  value aborts before anything is written, and a yes/no answers **no** regardless of its
  default — install must not read a dead ssh session as consent to start a unit or run `apt`.
  Every re-ask loop is bounded; an unbounded one over a stdin at EOF is a 100%-CPU hang.
- **The order inside `run()` is a correctness property.** The post-provision hook (schema
  migrations) runs **before** the broker topology step, and both before the restart. Declaring
  topology first meant a broker that was merely restarting aborted `update` with the new code
  already installed and the migrations not yet applied — and `Restart=on-failure` would then
  put that new code in front of the old schema at the next crash. Both network-touching steps
  are timeout-bounded, and refused broker credentials fail immediately rather than after five
  retries behind a generic message.
- **One reader for every AMQP declaration argument.** `brokerprovision.load_topology` is it:
  hh's runtime calls the same function instead of parsing the contract a second time. AMQP
  rejects a `declare` whose arguments differ from the existing object, so two readers of one
  contract are a latent crash loop — install declares the new shape, the service re-declares
  the old one on every start. For the same reason `aio-pika` is a dependency of the shared
  package that ships `brokerprovision`, not of each service that happens to remember it.

**Consequences:** given the two accounts, a fresh box is `git clone` + `sudo ./install` + six
answers. The remaining human prerequisites are those accounts, the HH app token, and answering
the login OTP. `HH_RABBITMQ_ADMIN_URL`/`_USER`/`_PASSWORD` are gone entirely — nothing needs
them any more.

**Documented in:** `CLAUDE.md` (rule 11d, rule 13), `docs/CONVENTIONS.md` §3,
`template-service-boilerplate/` (`provision.py` — `Secret`, `ConfigValue`, `ensure_secrets`,
`_fill_config`, `provision_broker_topology`, `_offer_start`, `--non-interactive`,
`--reset-secret`, `--config`; the new `brokerprovision.py`; `skeleton/install.py.tmpl` +
`update.py.tmpl`, which now import the declarations instead of restating them; `pyproject.toml`
— `aio-pika`; `README.md`; tests), `hh/` (`provision_extra.py` — declarations only, plus
migrations and schema vendoring; `install.py`/`update.py`; `src/hh/broker.py`;
`config.example.ini`; `README.md`; `tests/`). Two services touched ⇒ `hh`
0.3.5 → 0.4.0 and `template-service-boilerplate` 0.4.1 → 0.5.0 (both gain features).

## 2026-08-20 — One name per service everywhere: `jobsearcher-<service>`

**Context:** The database/role rename earlier today left `hh` answering to three different
names — PostgreSQL `jobsearcher-hh`, OS user/group `js-hh`, RabbitMQ user `js-hh`. The owner
ruled that all of them are `jobsearcher-hh`.

**Decisions (owner-set):**
- **`jobsearcher-<service>` is the project's one identifier per service** — PostgreSQL role and
  database, OS user and group, RabbitMQ user. Three independent namespaces, one name, so an
  operator never has to remember which prefix applies where. Supersedes the `js-<service>` OS
  user convention (CONVENTIONS §4, previously marked *[proposed]* — now settled).
- **The RabbitMQ vhost stays `jobsearcher`** — it is shared by every service (rule 13), not
  per-service, so it takes no suffix.
- **The prefix lives in the shared runtime**, `jobsearcher_service.provision` (`self.user =
  f"jobsearcher-{service}"`) and the skeleton unit template, so every service scaffolded by
  `new-service` inherits it. Nothing derives the user per service.
- **`new-service`'s name limit drops 29 → 20 chars.** The prefix grew from 3 to 12, and the OS
  username must still fit Linux's 32-char limit.
- **No migration was needed.** `install`/`update` converge the new names but leave an old OS
  account, PG role, or broker user in place, and never rewrite a live `hh.ini` — so the rename
  first shipped with a one-off cleanup runbook in `hh/README.md`. The owner then confirmed
  **`hh` has never been deployed**: no host has ever run `install`, the first one will create
  `jobsearcher-hh` directly, and the runbook was dropped again (v0.3.4) rather than left
  standing as destructive advice for a host that cannot exist. The underlying stance is
  unchanged and still applies to any future rename: install/update converge forward and never
  delete, and cleanup stays an operator runbook, never a `userdel`/`DROP ROLE` in the tooling.

**Documented in:** `docs/CONVENTIONS.md` §4–5, `template-service-boilerplate/`
(`provision.py`, `new-service.py`, `skeleton/__SERVICE__.service.tmpl`, `README.md`, tests),
`hh/` (`hh.service`, `config.example.ini`, `provision_extra.py`, `src/hh/broker.py`,
`README.md`). Two services touched ⇒ `hh` 0.3.2 → 0.3.3 and `template-service-boilerplate`
0.4.0 → 0.4.1 (rule 9, patch).

---

## 2026-08-20 — Per-service databases are `jobsearcher-<service>`, fenced off by `pg_hba.conf`

**Context:** `hh` needed its Postgres pair on the `timeweb-1` cluster, which is shared with
unrelated applications (`apiauth`, `apiweeek`, `plutonium`, `vpsfleet`). The owner asked for
database `jobsearcher-hh` plus a user of the same name "with access to this database only".

**Decisions:**
- **Naming is `jobsearcher-<service>` for both the database and its owning role** — one
  database per service, one role per database, the role named after the database. This
  supersedes the earlier placeholder pair (database `hh`, role `js-hh`) that
  `hh/config.example.ini` carried; `hh` now points at `jobsearcher-hh` for both.
- **The prefix earns its keep on a shared cluster:** every object this project owns is
  greppable at a glance and cannot collide with the foreign applications.
- **"Access to this database only" is enforced in `pg_hba.conf`**, not with ACLs: one line per
  service, `host jobsearcher-<service> jobsearcher-<service> 127.0.0.1/32 scram-sha-256`, and
  no `host all` fallback for app roles — so the credentials fail authentication against any
  other database. This is exactly how the cluster's four foreign apps are already fenced, so
  the convention is the host's, not ours.
- **`PUBLIC`'s default `CONNECT`/`TEMP` is left in place cluster-wide.** Revoking it is the
  textbook hardening, but it would reach into databases this project does not own; the HBA
  rule already makes it moot. Hardening scoped to *our* database stays available later.
- **The role is plain `LOGIN`** — no `SUPERUSER`/`CREATEDB`/`CREATEROLE`, no group
  memberships — and owns its database, which is what lets `dbmigration.py` create tables (on
  PG 15+ `public` is owned by `pg_database_owner`, so the owner needs no extra grants).
- ~~**`js-hh` still means the OS user and the RabbitMQ user.** Only the Postgres identifiers
  moved; the three namespaces are independent and renaming the other two would churn a
  deployed host for nothing.~~ **Superseded the same day** — the owner extended the rename to
  the OS user/group and the broker user; see the entry above.
- **The password never enters the repo** — host secret `/etc/jobsearcher/hh.db-password`,
  mode `0400` (rule 11c).

**Documented in:** `docs/ARCHITECTURE.md` (Database administration), `hh/README.md`
(prerequisites + first-time install), `hh/config.example.ini`, `hh/src/hh/db.py`. `hh` touched
⇒ `VERSION` 0.3.1 → 0.3.2 (rule 9, patch: config/doc change, no new feature).

---

## 2026-08-20 — The `timeweb-1` cluster is administered from this repo over `mcp-postgres`

**Context:** `hh` is built and Postgres-backed, and more DB-backed services follow, so the
project needs a working DBA path: create per-service databases and roles, grant them,
inspect schemas, tune the server. The cluster listens on `127.0.0.1` only, so there is no
remote `psql`; it already runs an `mcp-postgres` endpoint that the maintainer administers
other projects through.

**Decisions:**
- **The DBA path is the cluster's own `mcp-postgres` MCP endpoint**, wired in as the project
  MCP server **`timeweb-1-mcp-postgres`** (root `.mcp.json`). It is privilege-aware,
  re-measures its rights per call, and lets PostgreSQL be the final authority — so nothing
  here grants privileges the connected role does not already hold.
- **The token is never committed.** `.mcp.json` carries the header
  `Bearer ${TIMEWEB1_MCP_TOKEN}` and the value is expanded from the maintainer's
  environment. `.mcp.json` itself **is** committed — it holds only the URL and that
  reference, and per rule 1 the wiring is project memory that belongs in git. Written by
  hand, deliberately: `claude mcp add --scope project` would bake the literal token into the
  file.
- **The server keeps the name `timeweb-1-mcp-postgres`** (`<cluster>-mcp-postgres`) — the
  same name the maintainer's other repos use, so tool names and any allowlist entry are
  portable across projects.
- **Only read-only tools are pre-approved** (`.claude/settings.json`, committed). Every
  mutating tool — writes, DDL, role/grant changes, `postgresql.conf`/`pg_hba.conf` edits,
  `admin_sql`, backend signals — prompts on each use. Cluster mutations should be
  deliberate, and the cluster hosts unrelated databases besides this project's.
- **Schema migrations do not move here.** Per-service schema stays the job of each service's
  idempotent `dbmigration.py` (CONVENTIONS §11), which is what deploys run; the endpoint is
  for cluster-level administration only. Hand-applied DDL would desynchronize
  `schema_migrations` from the live schema.
- **`.claude/settings.local.json` is gitignored** — machine-local overrides are not project
  memory.

**Documented in:** `docs/ARCHITECTURE.md` (Deployment model → Database administration),
`.mcp.json`, `.claude/settings.json`, `.gitignore`. No service directory changed, so no
`VERSION` bump (rule 9).

---

## 2026-08-20 — `hh` login is latched and paced; provisioning gets a pre-restart hook

**Context:** A max-effort code review of the (unlanded) v0.3.0 change found 15 verified
defects. Most were one root cause wearing different hats: nothing distinguished *the user
changed their mind* from *a token died*, and nothing paced re-login — so an ordinary search
`401` could void a login parked on a human (burning the OTP they had just been emailed), and
an explicit logout was undone within one search interval, for ever, with no backoff. Fixed
before the change was committed, so this **amends the entry below rather than following it**.

**Decisions:**
- **`LOGGED_OUT` latches.** Automatic re-login is gated on the persisted state, so a signed-out
  account stays signed out across search cycles *and* restarts. Only `command.hh.login` clears
  it. Rationale: every attempt costs a real OTP email, and HH's anti-fraud gate escalates on
  precisely that pattern. `login_on_startup` still gates whether hh may log itself in at all;
  the latch is the narrower "and not after the user said no".
- **Failed *and parked* logins arm an exponential backoff** (60 s → 1 h, reset on success).
  Parking counts because nothing changes until a human answers. Constants, not config: this
  bounds how often hh may ask HH for a code, which is a property of the API, not a deployment
  preference.
- **A `401` is not user intent.** `invalidate()` no longer bumps the supersede epoch. New
  `mark_session_dead()` covers the one case that *is* terminal — a 401 on a **freshly
  refreshed** token — by dropping both tokens, since refreshing demonstrably cannot help.
  *Supersedes the "a `401` no longer clears the refresh token" bullet below, which was right
  about the refresh token and silent about the epoch.*
- **Logout clears local state before revoking, not after.** The §8 "clear on any outcome"
  promise could not hold in an `except` clause: `CancelledError` is a `BaseException`, so a
  SIGTERM mid-revoke skipped the clear entirely. Clearing first also closes the race where a
  concurrent refresh re-persisted a live session after the logout finished. Logout also
  **cancels the login task**, which unblocks the cooldown sleep, the human-solution wait and
  any in-flight request in one move — `cancel_pending()` reached only the second.
- **New `event.hh.login_failed`** (`{reason, detail, attempts}`) — the terminal counterpart to
  `solution_required`, which only ever means "a human is being asked". A login that exhausted
  its retry budget was otherwise invisible to anyone not tailing journald.
  `contract-queue-broker` `0.1.0` → **`0.1.1`**: adding a routing key is a **PATCH** under
  `docs/CONTRACTS.md` §0, where MINOR is the breaking axis — a MINOR bump would have broken
  every consumer's `^0.1` caret for an addition that broke nothing. Consumer constraints
  unchanged.
- **A missing `can_request_code_again_in` means "assume the cooldown", not "no cooldown".**
  The field is optional in the 201 schema, and the repo builds its column list from key
  *presence*, so writing `None` wiped any live deadline and let three generates fire back to
  back — the exact §4 violation the cooldown work set out to prevent. Absent ⇒ the observed
  ~59 s. The server's own value is never clamped (the sibling phone flow escalates it to ~3 h).
- **A refresh that yields no usable expiry is not a renewal.** Both tokens are still persisted
  (§7.2 "rotate = persist both"), but the row lands `EXPIRED` and `try_refresh()` returns
  False. Defaulting `expires_in` to `0` had minted an already-expired token recorded as
  `LOGGED_IN` — healthy in every log line, working nowhere, and re-spending a single-use grant
  every cycle.
- **`Retry-After` is a floor, never a replacement.** As a replacement, `Retry-After: 0` turned
  the 429 handler into an event-loop-speed retry storm against the server throttling us. No
  429 is captured in `docs/hhtracker`, so the whole path is hygiene, not conformance.
- **Response schemas are selected by discriminator, not by status alone.** The 403 schema pins
  `errors[0].value` to `captcha_required`, so keying on the status guaranteed a false
  `schema_mismatch` on every ordinary 403 — training the reader to ignore the one alarm §9
  exists to raise.
- **Validation degrades; it never refuses to start.** Vendoring `rmtree`s and re-copies the
  schema directory while the unit may be running, so a half-written file is a real state. Each
  file is now parsed independently, and an unknown schema *name* is warned about once instead
  of silently disabling that endpoint's checking.
- **The shared provisioner gained a `post_provision` hook**, run after the venv/unit and
  **before** the restart. `hh` was calling `provision_extra` *after* `provision.main()`
  returned — i.e. after the restart — so new code could meet an unmigrated table. The hook also
  retires hh's private copies of `chown`, restart and vendoring: `Provisioner.vendor_dir()` is
  now the one vendoring primitive, and `Config.getfloat()` the one float parser.
  `template-service-boilerplate` `0.3.0` → **`0.4.0`** (MINOR — three additive features).
- **Declare what you import.** `aiohttp` (used by hh's HTTP client) and `referencing` (used by
  its schema loader) were arriving only as transitives of `aio-pika` and `jsonschema`.
  Recorded as a general rule in `docs/CONVENTIONS.md` §11.
- **Fakes must not be more permissive than production.** `FakeRepo.upsert` now rejects any
  column outside `db._COLUMNS`, which the real repo silently drops, and a test ties `_COLUMNS`
  to the actual DDL. The two pagination tests were tautological — they sliced away the one
  element that distinguished a working page cap from a broken one — and are now
  mutation-checked. An autouse fixture restores the process-global `hh` logger between tests,
  which one test had been rebinding for the whole session.

**Documented in:** `hh/README.md`, `contract-queue-broker/README.md`, `docs/CONTRACTS.md` §0,
`docs/CONVENTIONS.md` §3 & §11. `hh` stays `0.3.0` — the fixes land in the same unlanded change.

---

## 2026-08-20 — `hh` renews its own session: refresh is primary, re-login is the fallback

**Context:** The v0.1.0 audit's remaining blockers were that nothing re-triggered login after a
`401` or the ~14-day expiry, that the resend cooldown aborted login instead of waiting (making
the documented anti-fraud→captcha escalation unreachable), and that a failed logout could leave
a live token in the DB. Between planning and implementing, a `git subtree pull` brought
`auth-flow-spec` **0.1.2 → 0.2.0**, which **closes the token-refresh gap**: a 2026-08-18 capture
finally caught the app performing the OAuth refresh grant. That reshaped the fix.

**Decisions:**
- **Refresh is the primary renewal path** (`POST /token`, spec §7.2) — *not* `/oauth/token`,
  which is `DELETE`-only for logout. Bare RFC-6749 grant: form-encoded body, **no**
  `Authorization` and **no** `feature-support-version` header, no `client_id`/`secret`/`scope`.
  Both tokens **rotate** (single-use), so the whole set is persisted or the next renewal breaks.
  Triggered by expiry, evaluated at startup and before use — never pre-emptively (§7.1).
- **A full re-login is only the fallback, and it runs in the background.** §7.1's literal
  "retry the original request once" assumes an interactive app where login is a foreground UX.
  hh is a pure worker whose login waits on a human publishing an OTP over RabbitMQ, so awaiting
  it would stall the search loop for hours. **Refresh** is awaited inline and the original
  request is retried once, exactly per spec; **re-login** is a tracked background task while the
  caller degrades to the application token. *A deliberate, bounded deviation from the letter of
  §7.1 that keeps its intent (recover, never loop).*
- **A `401` no longer clears the refresh token.** `invalidate()` used to null it — destroying
  the credential §7.1 says to recover with, at exactly the moment it is needed. Only a real
  logout (a server-side revoke) clears the whole set; a rejected grant (`400`/`401`/`403`) drops
  just the dead refresh token so the next cycle goes straight to re-login.
- **The resend cooldown is waited out, not treated as a dead end** (bounded by
  `[hh] max_cooldown_wait`, default 300 s). A `201` generate always sets a ~59 s cooldown, so
  aborting on it made `_MAX_LOGIN_CYCLES = 3` effectively 1 and left the documented
  `generate`→`400`→`generate`→`403 captcha_required` escalation unreachable. Waiting is also
  what §4 requires ("never call generate again before `can_request_code_again_in`"), so no
  cooldown is ever cleared to work around it.
- **Logout clears local state on any outcome** (§8). The old `except HhApiError` missed
  `CaptchaRequired` (an `HhError`, not an `HhApiError`), transport errors and timeouts — and
  since logout ran as a bare `asyncio.create_task`, the exception vanished. Background auth
  tasks now go through `AuthManager.spawn`, which tracks them for shutdown **and logs failures**.
- **Runtime response validation uses the real JSON Schemas, vendored** (§9). `install`/`update`
  copy `docs/hhtracker/auth-flow-spec/schemas/` into `vendor/hh-api-schemas/` and check the
  spec's `VERSION` against `SPEC_CONSTRAINT` (`^0.2`), failing loudly on a breaking bump.
  Deliberately **outside** `contracts.toml`: rule 10 governs inter-service protocols, and these
  are upstream reference docs. Each document is re-based on one canonical local URI so
  cross-file `$ref`s resolve — upstream `$id`s carry inconsistent versions (`0.1.0` and `0.2.0`),
  so resolution would otherwise work only by coincidence.
- **`jsonschema>=4.23` is an approved library** (CONVENTIONS §11) for schema validation. It is
  the only new dependency; validation **never raises** into a live call and **never logs a body**
  — jsonschema's own error message quotes the offending instance, and these payloads are tokens.
- **`docs/hhtracker` stays a read-only mirror.** The spec bump was taken by the documented
  `git subtree pull`, not by editing in place.

**Documented in:** `hh/README.md`, `hh/config.example.ini`, `docs/CONVENTIONS.md` §11.
`hh` `0.2.0` → `0.3.0` (rule 9, MINOR). No `contract-queue-broker` change.

---

## 2026-08-18 — `hh` is a pure worker; RabbitMQ is its only communication layer

**Context:** A functionality audit of `hh` v0.1.0 found the service could never complete a
login as shipped. The command plane was gated off by default (`[rabbitmq] enabled = false`),
and the default interaction seams only park — so nothing could deliver an emailed OTP. A
draft remediation proposed adding an HTTP control surface; the owner rejected it and the
project's own rules agree.

**Decisions:**
- **RabbitMQ is `hh`'s only communication layer.** No HTTP control API. `contract-http-api`
  does not exist in this repo, so an ad-hoc HTTP control surface would be an inter-service
  protocol with no governing contract-service — a rule 10 violation. The
  `contract-queue-broker` topology already specifies the whole control plane
  (`command.hh.{login,submit_code,captcha_solution,logout}` +
  `event.hh.solution_required`), and `hh` already implements it.
- **The broker is required, not optional.** `[rabbitmq] enabled` is **removed**;
  `broker-password` joins `db-password` and `app-token` as a required secret in
  `install.py`/`update.py`, and the vhost/user/permissions are reconciled on every run.
  *Supersedes the 2026-07-18 bullet "Gated by `[rabbitmq] enabled` (default off) so `hh` runs
  without a broker"* — that claim was true of the process but not of its purpose.
  *Superseded in part by 2026-08-21 (rule 11d): the vhost, user and permissions are a **host
  prerequisite** and are reconciled by nothing in this repo. What install reconciles on every
  run is the exchange and the queues the service owns.*
- **`hh` runs as a pure worker** — `[http] host` is blank, so no HTTP server starts. It has
  no service-specific routes, and `/health` + `/version` are service metadata
  (`CONTRACTS.md` §1), not a control plane. `Service.health()` is kept dormant so setting
  `[http] host` re-exposes both with no code change.
- **Auth state is observed through the log and the DB.** Every transition (`reconciled`,
  `logged_in`, `awaiting_solution`, `token_expired`, `logged_out`) emits one structured line
  carrying `auth_state` / `token_valid` / `last_login_at`, read back from `hh_account` so the
  line always reflects what was persisted. **No new broker event** — rule 13 says add topology
  only when a real flow needs one, and nothing consumes such an event yet.
- **`contract-queue-broker` stays at 0.1.0.** Every routing key this change relies on already
  exists, and `event.hh.solution_required`'s `context` is free-form.
- Broker connection uses the same bounded retry-then-fail pattern as `db.create_pool`, and
  AMQP userinfo is scrubbed from any error text before it reaches the log (secrets are never
  logged).

**Still open** (audit findings not addressed here): no re-login after a `401` or token expiry
(`auth-flow-spec/IMPLEMENTATION_GUIDE.md` §7.1); the resend cooldown aborts login instead of
waiting, making the documented anti-fraud→captcha escalation unreachable; a failed logout can
leave the token in the DB; no runtime response-schema validation; `broker.py` has no tests.

**Documented in:** `hh/README.md`, `hh/config.example.ini`, `README.md`,
`docs/ARCHITECTURE.md`. `hh` `0.1.0` → `0.2.0` (rule 9, MINOR). Note this breaks existing
deployments (a `broker-password` secret is now mandatory); MAJOR remains the owner's call.

---

## 2026-07-18 — First service `hh`: standalone HH source, Postgres state, RabbitMQ command plane

**Context:** Implementing the first runtime service. The owner directed a service literally
named **`hh`** (not a `source-collector` adapter), persisting **whole state in the DB**, with
login/logout triggers and captcha/OTP solving left TBD and the control surface proposed as a
**RabbitMQ contract**. This is the repo's first PostgreSQL service, first contract-service,
and first RabbitMQ consumer, so it also sets those patterns.

**Decisions:**
- **HH is a first-class `hh` service**, not a `source-collector` adapter — it is a source
  **and** a writer (unified-format conversion moves to a future shared formatter library,
  below). *Supersedes in part the 2026-07-13 "HH is one source / `source-collector` adapter"
  framing; the doc-vendoring decisions there stand.*
- **Whole state — including the user access/refresh tokens — is persisted in PostgreSQL**
  (`hh_account`), not in `/etc/jobsearcher/hh.<kind>` secret files (owner directive). The DB
  and `/var/lib` are owner-only; tokens are never logged. HH's `docs/hhtracker` guidance to
  use an OS secure store is overridden by this directive.
- **`hh` establishes the DB pattern:** raw `asyncpg` (no ORM), versioned plain `.sql` under
  `src/hh/sql/`, applied by an idempotent **`dbmigration.py`**. Since the shared
  `provision.py` has no DB hook, `install.py`/`update.py` invoke the migration runner (under
  the venv) after provisioning succeeds.
- **`contract-queue-broker` is created (v0.1.0) as the first contract-service** — the RabbitMQ
  topology (vhost `jobsearcher`, one durable topic exchange `jobsearcher`, `command.hh.*`
  queue + `event.hh.solution_required`). `hh` consumes it (vendored via `contracts.toml`) as
  its command/control plane: login/submit-code/captcha/logout commands in, solution-required
  events out. ~~**Gated by `[rabbitmq] enabled` (default off)** so `hh` runs without a
  broker.~~ *Superseded 2026-08-18 — the broker is required and is `hh`'s only communication
  layer.*
- **Secret-kind naming resolves the latent `.password` collision.** CONTRACTS §4 (Postgres
  password) and CONVENTIONS §11 (RabbitMQ password) both used `/etc/jobsearcher/
  <service>.password`; a service using both needs distinct kinds. Adopted for `hh`:
  **`db-password`**, **`broker-password`**, plus HH **`app-token`**.
- **Captcha / SMS-OTP / email-code entry and the logout command trigger are TBD seams**
  (`src/hh/interaction.py`, RabbitMQ commands). The orchestration/state machine and the
  logout logic are implemented; the human/solver hand-off and real trigger transport are not.
- **Planned (deferred): a shared, vendorable formatter/adapter library** that converts each
  source's raw records into the project's unified vacancy format — a new shared-module class
  linked at install/update like the contracts. `hh` (and future sources) will be writers
  through it; v0.1 logs search results only.

**Documented in:** `hh/README.md`, `contract-queue-broker/README.md`, `docs/ARCHITECTURE.md`
(service list), `docs/CONVENTIONS.md` §11 + `docs/CONTRACTS.md` §4 (secret-kind split),
`README.md` (service list). New services `hh` + `contract-queue-broker` born at `0.1.0` (rule
9: new services, no bump).

---

## 2026-07-13 — Vendor the `hhtracker` HH-API docs into `docs/hhtracker/` via git subtree

**Context:** The reverse-engineered HH (hh.ru) mobile-API reference and a versioned,
implementation-ready auth-flow spec live in a separate owner-owned repo
(`samthesuperhero/hhtracker`, MIT). They are seed reference for the HH source
implementation — there is **no** `hhtracker` service.
_(Superseded in part 2026-07-18: HH is now built as the first-class `hh` service, not a
`source-collector` adapter — see that date's entry. The subtree-vendoring decisions below
stand.)_
The material must live **in-repo** (rule 1: memory lives in git, with the project), not as
an external pointer. Mechanism choice: `git subtree` vs `git submodule`.

**Decisions:**
- **Vendor via `git subtree`, not a submodule.** Subtree materializes the actual files
  under `docs/hhtracker/` — browsable/grep-able, LF-normalized by our `.gitattributes`, and
  present on a plain clone — which is what rules 1–2 require. A submodule stores only a
  pinned pointer whose content is external and absent on a plain `git clone`; **rejected**.
- **Placement `docs/hhtracker/`** — reference material under `docs/`, mirroring
  `docs/deepinfra-schemas/`. It is **not** a service: no `VERSION`/unit/OS-user, and it is
  exempt from the service-layout conventions.
- **Squashed import** (`--squash`) keeps upstream's granular history out of this repo's log;
  the merge still records provenance (`Squashed … from commit 21c9bd9`).
- **One-command manual refresh (rule-8-clean).** A named git remote `hhtracker` is
  configured; refresh is a human-run
  `git subtree pull --prefix=docs/hhtracker hhtracker main --squash`. **No** automated or
  unattended sync — that would violate rule 8 ("never commit without explicit human
  confirmation").
- **Treat `docs/hhtracker/` as a read-only mirror.** Edit the docs upstream in `hhtracker`,
  then pull; local edits here would diverge and conflict on the next subtree pull.

**Documented in:** `README.md` (documentation map + repository layout), `docs/ARCHITECTURE.md`
(`source-collector` reference note); import commits `4ec14b7` (squash) + `9b35705` (merge).
No service directory touched ⇒ no `VERSION` bump (rule 9).

---

## 2026-07-09 — `update` restarts on change; config additions surfaced as `.ini.new`

**Context:** Follow-up to the template hardening pass, implementing items #1–2 of the
`CODE-REVIEW-2026-07-09.md` "Proposed future features" — closing the gap between what
CONVENTIONS §3 mandates and what `provision.py` did. Both land once in the shared
`jobsearcher_service` runtime, so every stamped service inherits them.

**Decisions:**
- **`update` restarts on change by default, with a `--no-restart` escape.** Previously an
  `update` never restarted (restart was gated only on `--start`), so it pulled new code but
  the running service kept the old code until a manual restart. Now `update` restarts when
  the **unit, code, or a vendored contract** changed; `--no-restart` suppresses it (logged as
  needing a manual restart) and `--start` still forces a restart. **Scope: `update` only** —
  `install` still starts/restarts only with `--start` (fresh install: the admin places
  secrets, then starts).
- **"Code changed" = git `HEAD` advanced during the pull.** `git pull` is the sanctioned
  update flow and `ensure_venv` force-reinstalls the local sources unconditionally (so it
  offers no signal), so HEAD advancing is the code-change proxy. An over-restart (e.g. HEAD
  moved for a docs-only change) is safe; a *missed* restart ships stale code, which is the bug
  being fixed.
- **Config additions surface as `/etc/jobsearcher/<service>.ini.new`.** _[Superseded 2026-08-22 — `update` now merges into the live file; the `.new` remains only for a config it cannot parse. The structural `[DEFAULT]`-aware key diff below is unchanged and still the basis of the merge.]_ The live `.ini` is
  never overwritten; when a template upgrade adds keys the host file lacks, a copy of the new
  example is written as `<service>.ini.new` (mode `0444`) for the admin to merge, and a stale
  `.new` is removed once resolved. New keys are detected structurally (section/key set diff via
  `configparser(interpolation=None)`, `[DEFAULT]`-aware) — a value-only host edit produces no
  `.new`.
- **`systemd_dir` is an injectable `Provisioner` param** (default `/etc/systemd/system`),
  mirroring `config_dir`/`opt_root`, so unit-change detection and restart planning are testable
  off-Linux via `--dry-run` plans and pure predicates (`_unit_is_changed`, `_should_restart`).

**Verification:** base-package suite `test_provision.py` grew with ~18 cases (matrix of the
restart decision, unit/contract change detection, `.new` write/idempotency/stale-removal,
`_config_additions` incl. `[DEFAULT]` and malformed input); full template suite **132 pass,
1 Linux-only skip**. The real `git`-pull-advance → restart and the `systemctl restart` firing
remain host-validated alongside the other Linux-only provisioning paths.

**Documented in:** `template-service-boilerplate/docs/CODE-REVIEW-2026-07-09.md` (items marked
resolved), CONVENTIONS §3, `provision.py` docstrings/comments; `VERSION` → 0.3.0 (MINOR).

---

## 2026-07-09 — Template hardening pass + expanded base-package test suite

**Context:** Deep code review of `template-service-boilerplate` (esp. the shared
`jobsearcher_service` runtime) ahead of stamping real services from it. The template is
the root of every future Python service, so latent bugs here would be inherited N times.

**Changes (bug fixes + robustness — no API breaks):**
- **Config never crashes on a `%`** — `load_config` builds its `ConfigParser` with
  `interpolation=None`, so a config/env value containing a bare `%` (URLs, patterns) is
  stored verbatim instead of raising at `get()`. Env-override parsing also ignores empty
  option/section keys.
- **Logging tolerates a bad `log_level`** — a misspelled/numeric level in host config no
  longer crashes startup (which would restart-loop under systemd); it falls back to `INFO`
  and logs a one-line warning.
- **Contract version checks fail clearly** — a malformed `VERSION` or an unsupported
  constraint operator now raises `ContractError` (caught by `provision.main`) instead of a
  raw `int()` `ValueError`.
- **Contract vendoring is genuinely idempotent** — re-vendoring is skipped when the
  `.contract-version` stamp already matches (no `rmtree`/`copytree` churn), matching the
  documented behaviour; and a vendor `target` that is absolute or escapes the service root
  is rejected before any `rmtree`.
- **Stricter service names** — the `new-service` generator rejects leading/trailing/double
  hyphens, names > 29 chars (so `js-<name>` fits the 32-char user limit), and names that
  map to a Python keyword.
- **Out-of-box tests** — generated services ship a `tests/conftest.py` that wires
  `sys.path`, so `pytest` runs from a fresh scaffold before `install.py` builds the venv.
  `build_test_context` is now hermetic (ignores ambient `JOBSEARCHER_*` vars).

**Verification:** base-package suite grew 19 → 106 tests (105 pass, 1 Linux-only skip),
covering every module plus an end-to-end scaffold-and-run test. Linux-only paths
(users/modes/systemd/venv) remain validated on the host.

**Documented in:** full report in
`template-service-boilerplate/docs/CODE-REVIEW-2026-07-09.md`;
`template-service-boilerplate/README.md`, `VERSION` (→ 0.2.0), in-code docstrings;
behaviour unchanged for callers.

---

## 2026-07-09 — DeepInfra endpoints, Bearer auth, per-service keys, per-service LLM choice

**Context:** The 2026-07-08 DeepInfra decision fixed the provider and models but left the
concrete endpoints, the auth header, how API keys map to services, and how a service picks
an LLM unspecified. Locking those. All five model input/output schemas are now filled from
the DeepInfra API reference (translated to clean JSON Schema 2020-12).

**Decision (owner-set):**
- **Endpoints** — one per model, `https://api.deepinfra.com/v1/inference/<provider>/<model>`:
  - `https://api.deepinfra.com/v1/inference/Qwen/Qwen3-Embedding-8B`
  - `https://api.deepinfra.com/v1/inference/Qwen/Qwen3-Reranker-8B`
  - `https://api.deepinfra.com/v1/inference/Qwen/Qwen3.6-35B-A3B`
  - `https://api.deepinfra.com/v1/inference/deepseek-ai/DeepSeek-V4-Flash`
  - `https://api.deepinfra.com/v1/inference/deepseek-ai/DeepSeek-V4-Pro`
- **Auth** — `Authorization: Bearer <token>`, where `<token>` is the service's DeepInfra API
  key (host secret `/etc/jobsearcher/<service>.token`, rule 11c).
- **Keys are per service** — each service has its own key; a key works for **any** model, so
  a service uses its single key for whatever models it calls.
- **LLM choice is per service** — a service that needs an LLM may use **any** of the three
  candidates (`Qwen/Qwen3.6-35B-A3B`, `deepseek-ai/DeepSeek-V4-Flash`,
  `deepseek-ai/DeepSeek-V4-Pro`). This **refines** the earlier "final LLM pick TBD": there
  is no single fixed model — each service chooses, and the **selection strategy is decided
  later**.
- **Schemas filled** — all five models' `*.input/output.schema.json` are now populated from
  the DeepInfra API reference, replacing the stubs.

**Still open:** the per-service LLM selection strategy.

**Documented in:** `docs/deepinfra-schemas/README.md`, `docs/ARCHITECTURE.md` (AI inference),
`docs/CONTRACTS.md` §4, and harness memory.

---

## 2026-07-08 — AI models via DeepInfra (HTTP JSON API, raw aiohttp); DB migration runner; Telegram split

**Context:** The 2026-07-08 tooling entry left the **embedding provider** and the **SQL
migration runner** open, and the Telegram surface was a single service. Resolving those.

**Decision (owner-set):**
- **AI inference provider = DeepInfra**, called over its **HTTP JSON API** (HTTP POST,
  `Content-Type: application/json`) with **raw `aiohttp`** — **not** the `openai` SDK or any
  wrapper. One base URL + API token. Each model's request/response is pinned by an explicit
  **input/output JSON schema** committed under `docs/deepinfra-schemas/`. All three model
  roles run there:
  - **LLM** (vacancy normalization + application drafting): candidates
    `Qwen/Qwen3.6-35B-A3B`, `deepseek-ai/DeepSeek-V4-Flash`, `deepseek-ai/DeepSeek-V4-Pro`
    — final pick **TBD**.
  - **Embeddings** (→ Qdrant): `Qwen/Qwen3-Embedding-8B`.
  - **Reranker** (RAG match ranking): `Qwen/Qwen3-Reranker-8B`.
  This **supersedes** the earlier "default LLM = Anthropic Claude" for the app's own LLM
  use; the provider stays configurable. The DeepInfra token is a host secret.
- **SQL migrations:** a service that needs schema migrations carries an idempotent
  **`dbmigration.py`** next to `update.py` — **only** for **PostgreSQL-connected** services.
- **Telegram = two services:** `telegram-bot` and `telegram-app`, for different purposes
  (both on Telethon, which handles bot and full user-account MTProto sessions).

**Still open:** the final LLM model among the three candidates; the concrete per-service
purposes of `telegram-bot` vs `telegram-app`.

**Documented in:** `docs/ARCHITECTURE.md` (AI inference + services + open-decisions),
`docs/CONVENTIONS.md` §1 + §11, `docs/CONTRACTS.md` §4, `README.md`, `CLAUDE.md`
(How to work here), and harness memory.

---

## 2026-07-08 — Tooling & client libraries: RabbitMQ, PostgreSQL/asyncpg, Qdrant, Telethon

**Context:** `ARCHITECTURE.md` listed the concrete broker (Redis Streams / NATS / …)
and the vector store (pgvector vs Qdrant) as **open**, and named no client libraries.
Time to lock the tools, their async Python clients, and the dependency-version style.

**Decision (owner-set):**
- **Queue broker = RabbitMQ**, single vhost `jobsearcher`, minimal authz (each service
  one user, vhost-restricted, full perms within it). **Binding — added as CLAUDE.md
  rule 13.** Python client **`aio-pika`**.
- **Relational store = PostgreSQL**, accessed with **raw `asyncpg`** (no ORM;
  migrations as versioned plain `.sql`).
- **Vector store = Qdrant** (dedicated), async client **`qdrant-client`** (chosen over
  in-Postgres pgvector).
- **Telegram = Telethon** — the **full application/MTProto protocol**, not Bot-API-only.
- HTTP stays **`aiohttp`**.
- **Version constraints use `>=` lower bounds only** (no upper caps). Shared deps
  (`aiohttp`, test tooling) live in the base-package `pyproject.toml`; broker/DB/
  vector/Telegram clients are declared **per consuming service**.

**Supersedes:** the "concrete broker still open (Redis Streams / NATS)" note in the
2026-07-07 contract-services entry, and the pgvector-vs-Qdrant open item.

**Still open:** ~~embedding provider/model; the exact SQL migration runner~~ (superseded —
see the "AI models via DeepInfra" entry above: embeddings `Qwen/Qwen3-Embedding-8B`, and an
idempotent `dbmigration.py` as the migration runner).

**Documented in:** `CLAUDE.md` rule 13; `docs/ARCHITECTURE.md` (Data stores +
Inter-service comms + Open-decisions checkboxes); `docs/CONVENTIONS.md` §11;
`docs/CONTRACTS.md` §0/§4/§8; `README.md`.

---

## 2026-07-08 — `update` force-reinstalls the local base package + service into the venv

**Context:** The shared `jobsearcher_service` base package reaches a real service by being
pip-installed from the sibling `template-service-boilerplate/` checkout into the per-service
venv (it is **not** vendored — vendoring is contracts-only). `Provisioner.ensure_venv` ran the
same local-path installs for `install` and `update` with no `--force-reinstall`. Because the
distribution version is static (`VERSION` via `[tool.setuptools.dynamic]`), on `update` pip
reported the package "already satisfied" after `git pull`, so **changed base-package (and
service) code was not rebuilt into the venv** — a fresh install worked, but updates silently
shipped stale code.

**Decision:** After the normal dependency-resolving installs, `ensure_venv` now
**force-reinstalls the two local sources**: `pip install --force-reinstall --no-deps
--no-cache-dir <template-service-boilerplate> <service_root>`. `--no-deps` keeps the dep tree
(installed by the prior step) from being needlessly reinstalled each run; `--no-cache-dir`
defeats the same-version wheel cache so a same-version source change still rebuilds. Idempotent
and safe to re-run. This keeps the "installed into the venv, not vendored" model (contracts
remain the only vendored artifacts) while making `update` actually propagate changes.

**Verification:** `template-service-boilerplate` test suite passes (dry-run plan now shows the
force-reinstall; `provision` import stays aiohttp-free). Full venv rebuild is Linux-only.

**Documented in:** `docs/CONVENTIONS.md` §3 step 6 and §10.

---

## 2026-07-08 — Service template built as `template-service-boilerplate/`

**Context:** Rule 12 mandated a shared service template but left its inheritance
mechanism and directory name open (see the 2026-07-07 entry below). This resolves
those and records the build.

**Decision (owner-set for the two open points; engineering choices confirmed):**

- **Directory name = `template-service-boilerplate/`** (supersedes the earlier
  `service-template/` proposal). Versioned; **definition/tooling-only** — no OS user,
  systemd unit, or process, an exception to the runtime parts of rules 4 & 6 (like the
  contract-services).
- **Inheritance mechanism = both.** (a) A shared base package **`jobsearcher_service`**
  (the runtime: asyncio entrypoint + SIGTERM/SIGINT graceful shutdown, config/secrets
  by name, structured logging, `/health` + `/version`, `sd_notify`, contract
  compatibility, and the idempotent `provision.py` install/update logic), installed
  into each service's venv and imported by it. (b) A **`new-service`** copy-scaffold
  generator that stamps a thin `<service>/` from `skeleton/`; the generated service
  depends on the base package and its `install.py`/`update.py` are thin wrappers over
  `jobsearcher_service.provision` (imported from the sibling checkout before any venv
  exists — that import path is deliberately aiohttp-free).
- **HTTP framework = `aiohttp`**; **Python baseline = 3.12+** (resolving two
  `ARCHITECTURE.md` open decisions). Shared-library approach resolved to the
  `jobsearcher_service` base package (non-protocol shared code); inter-service
  *protocol* sharing stays with the contract-services.

**Convention:** service dirs are hyphenated (`source-collector`); the importable
package is the underscore form (`source_collector`), used by `python -m <pkg>` and the
unit `ExecStart`.

**Verification:** base-package test suite (config/secrets/lifecycle/http/contracts/
generator/provision) passes; a scaffolded service's generated smoke tests pass against
the base package; its `install.py --dry-run` plans correctly under the pre-venv system
Python. Full install/update (users, modes, systemd, venv) is Linux-only and validated
on the host.

**Documented in:** `CLAUDE.md` rule 12, `docs/CONVENTIONS.md` §10,
`docs/ARCHITECTURE.md` (open decisions + shared code), `README.md`,
`template-service-boilerplate/README.md`.

---

## 2026-07-07 — Python services must derive from a shared service template (rule 12)

**Context:** Owner directive to standardize how Python services are created.

**Decision (owner-set, binding — added as CLAUDE.md rule 12):** New Python services
are created from (inherit) a ready **service template / boilerplate**, never
hand-rolled. The template pre-implements the common runtime that every service
inherits: an asyncio service built for systemd; SIGTERM/SIGINT handling with
**absolutely graceful shutdown**; config + secrets loaded at startup **by service
name** (rule 11); logging; a **pre-wired prod-side test suite**; the standard
scaffolding (`VERSION`, install/update tooling, unit file, `contracts.toml`) and
common basics (e.g. `/health`, `/version`).

**Status:** the template is **not yet built** — implementing it is an explicit
scheduled next step (proposed dir `service-template/`, versioned). Do **not** scaffold
services ad hoc before it exists.

**Open:** the inheritance mechanism (copy-scaffold vs shared base package vs both) and
the template directory name.

**Documented in:** `CLAUDE.md` rule 12, `docs/CONVENTIONS.md` §10, `docs/ARCHITECTURE.md`.

---

## 2026-07-07 — Host deployment layout (rule 11): /opt, shared /etc, config & secret modes

**Context:** Owner directive fixing on-host locations, ownership, and permission
modes for deployed runtime services.

**Decision (owner-set, binding — added as CLAUDE.md rule 11):**

- **Code (11a):** every deployed service's prod location is
  `/opt/jobsearcher/<service>/`, owned by that service's OS user.
- **Config (11b):** all services share `/etc/jobsearcher/`; each service's config is
  the flat file `/etc/jobsearcher/<service>.ini` (INI), owned by the service's OS
  user, mode `0444` (`-r--r--r--`, world-readable → no secrets in config).
- **Secrets (11c):** all secrets share `/etc/jobsearcher/`; each is a flat file
  `/etc/jobsearcher/<service>.<kind>` (`<kind>` = `token`, `password`, …), owned by
  the service's OS user, mode `0400` (`-r--------`, owner-only).

**Consequences / updates:** host **config format is now INI** (superseding the
earlier TOML draft) and lives in flat files rather than per-service subdirectories;
`install.py`/`update.py` own `/opt/jobsearcher/<service>` as the service user and
enforce the `/etc/jobsearcher/<service>.ini` (`0444`) and
`/etc/jobsearcher/<service>.<kind>` (`0400`) owner+mode; the systemd unit no longer
uses `ConfigurationDirectory=` (the `/etc` dir is shared). The repo-side
`contracts.toml` manifest (rule 10) stays TOML. Documented in `CLAUDE.md` rule 11,
`docs/CONVENTIONS.md` §§3–5, `docs/CONTRACTS.md` §4, `docs/ARCHITECTURE.md`.

---

## 2026-07-07 — Inter-service contracts as versioned, vendored contract-services

**Context:** Owner directive on how inter-service communication is defined, versioned,
and shared.

**Decision (owner-set, binding — added as CLAUDE.md rule 10):**

- The three inter-service communication contracts — **(A) queue-broker**,
  **(B) http-api**, **(C) websocket-api** — are each a **dedicated top-level
  directory** with its own `VERSION` (`contract-queue-broker`, `contract-http-api`,
  `contract-websocket-api`). They are **definition-only** (no
  systemd unit / OS user / process — an explicit exception to the runtime parts of
  rules 4 & 6).
- Every consuming service **declares and tracks** which contracts and which versions
  it is compatible with (a `contracts.toml` manifest).
- A consuming service's `install.py`/`update.py` MUST **check compatibility**
  (contract `VERSION` vs the declared SemVer constraint; fail clearly on mismatch)
  and then **vendor (copy)** the required contract into the target directory inside
  the service.
- In the repo, contracts live **only** as the isolated contract-services; vendored
  copies inside consumers are **deploy-time artifacts, never committed** (gitignored).

**Documented in:** `CLAUDE.md` rule 10, `docs/CONTRACTS.md` §0, `docs/CONVENTIONS.md`
§9, `.gitignore` (`vendor/`).

**Confirmed by owner (2026-07-07):** (a) contract-services are *definition-only*
(exempt from systemd/OS-user and from install-as-runtime); (b) the `contract-`
directory naming; (c) vendored copies are gitignored rather than committed.

**Still open:** ~~concrete broker behind `contract-queue-broker` (Redis Streams / NATS
/ …) and the HTTP framework~~ (superseded — broker = **RabbitMQ**, HTTP = **aiohttp**;
see the 2026-07-08 tooling entry above); `contracts.toml` schema details remain open.
The governance model is decided.

---

## 2026-07-07 — Automatic per-service version bump before every commit

**Context:** Owner directive to make version numbers advance on their own with each
commit, without being asked.

**Decision (owner-set, binding — added as CLAUDE.md rule 9):** Before every commit,
the assistant automatically bumps the `VERSION` of **each service directory the
commit modifies**:

- **PATCH** by default (`+0.0.1`).
- **MINOR** when the commit adds a feature to that service (PATCH resets to `0`).
- **MAJOR is never auto-bumped** — breaking bumps are a manual owner decision.
- **Scope: only touched services.** Commits that change no service (root/docs/shared
  only) get no bump; there is **no** project-level root VERSION.
- The `VERSION` change is staged in the **same commit** as the code it versions.

**Interaction with rule 8:** the bump is part of *preparing* the commit; the commit
itself still requires explicit human confirmation.

---

## 2026-07-07 — Project rules & foundation established

**Context:** Project kickoff. Owner laid down the governing rules and asked to put
them down, remember them, and document the foundation.

**Decisions / directives (owner-set, binding):**

1. Project "memory" (rules, settings, directives, decisions) is kept **in-repo and
   committed to git** — canonically in `CLAUDE.md`, `docs/`, and this log. A copy is
   mirrored into the Claude Code harness memory for cross-session recall, but the
   in-repo copy is authoritative.
2. Docs to maintain: root `README.md`, `docs/ARCHITECTURE.md`, `docs/CONTRACTS.md`,
   per-service `README.md` (+ per-service architecture doc when warranted).
3. One directory per service in the repo root; directory name == service name; each
   service carries its own `VERSION` (SemVer).
4. Backend stack: Python, asyncio + async libs; runs as a systemd service on Linux;
   handles SIGTERM/SIGINT; graceful shutdown.
5. Web frontend: pure static HTML+CSS+JS; async HTTP `fetch` + WebSockets; graceful
   HTTP/WS error-handling coverage.
6. Each service ships idempotent `install.py` + bash `install` wrapper and
   idempotent `update.py` + bash `update` wrapper (with default params).
7. `install.py` provisions from an already-cloned repo (git pull, OS users, unit
   files, dirs, config, copies, owners, modes). `update.py` pulls from git itself,
   then idempotently reconciles to the updated state.
8. Git: **LF-only** line endings; prefer committing to `main` (ask before
   branching); always prepare the commit but never commit without explicit human
   confirmation.

(Rule 9 — automatic per-service version bump — was added shortly after; see the
entry above.)

**Foundation added this commit:** `.gitattributes` (LF enforcement), `.editorconfig`,
`.gitignore`, expanded `README.md`, `CLAUDE.md`, and `docs/{ARCHITECTURE,CONTRACTS,
CONVENTIONS,DECISIONS}.md`.

**Notes:** Local `core.autocrlf=true` on the owner's Windows machine is overridden
by `.gitattributes` (`eol=lf`), so LF is guaranteed in the working tree regardless.

**Open (see `docs/ARCHITECTURE.md` for the full list):** Python version, backend
HTTP framework, inter-service transport, vector store, embedding provider,
shared-library approach, standalone vs folded `orchestrator`/`rag-store`.
