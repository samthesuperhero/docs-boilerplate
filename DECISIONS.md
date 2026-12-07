# Decisions

Running append-only released-decision log for {{PROJECT_NAME}}. Newest entry first. Keep entries concise but include enough context and consequences for a future developer to avoid re-litigating the choice.

## Rules

- Record significant architecture, protocol, security, data, deployment, dependency, and operational decisions, including alternatives and tradeoffs that shaped the result.
- Amend an uncommitted draft before release. Once committed/released, every entry is immutable: do not edit its status, append a backlink, correct it in place, or delete it. A later correction or decision is a new entry.
- To replace a released choice, put `Supersedes` with a stable date/title heading link in the **new** entry. Never edit the old released entry to say “Superseded by.” List multiple prior entries explicitly when one decision replaces several; do not create supersession cycles.
- `Status` is the status when that entry was released, not a mutable global current-state field. Determine the effective choice by reading newest first and following `Supersedes` links: a referenced old entry is historical even if its immutable status still says `active`; the newest active entry not superseded by a later entry is effective.
- Dated entries may mention the version associated with a historical release. Current version still lives only in `VERSION`.
- Do not copy implementation status or decisions from another project’s boilerplate sources. Instantiate this log with actual project decisions only.
- Link relevant contracts, migrations, tests, and review evidence.

## Entry template

Copy the block below and replace its prompts. Remove unused optional fields.

```markdown
## YYYY-MM-DD — Short decision title

**Status:** active | deferred

**Context:** The problem, constraints, observed evidence, and why a decision is needed now.

**Decision:** The selected behavior and its exact scope. State invariants and ownership clearly.

**Alternatives considered:** Viable alternatives and why they were rejected or deferred.

**Consequences:** Operational, compatibility, security, migration, and maintenance effects. Include accepted residual risk.

**Rollout and recovery:** Required consumer/migration/deploy order, rollback, and verification.

**Supersedes:** [YYYY-MM-DD — Prior decision title](#yyyy-mm-dd--prior-decision-title); remove this field for a new topic.

**References:** Related contracts, code paths, tests, and other decisions.
```

## Worked supersession example

The example below is illustrative, not an instantiated project decision. The new entry appears first and replaces the old one through its own `Supersedes` field. The old released entry remains byte-for-byte unchanged; its historical `active` status is not edited. A reader therefore selects “Server-side session revocation” as effective and can still inspect the prior choice.

```markdown
## 2026-02-01 — Server-side session revocation

**Status:** active

**Supersedes:** [2026-01-10 — Signed-only browser sessions](#2026-01-10--signed-only-browser-sessions)

**Decision:** Every browser session has server-side revocation state; logout revokes its SID before success.

**References:** SECURITY.md authentication contract and copied-session revocation tests.

## 2026-01-10 — Signed-only browser sessions

**Status:** active

**Decision:** Signed cookies carry expiry and have no per-session server-side state.
```

<!-- Newest actual project entry goes above this comment. -->
