# Verify a generated product

Use the Python validator before implementation and after rendering as described in [selection](SELECTION.md). Keep the source snapshot immutable. For every acceptance run record revision, target release, exact commands, exit status, observed outcome and any skipped checks. Label design targets and unexecuted checks explicitly.

## Agent review

- Trace the first product operation from user input through the real entry point to an observable result. Verify the root README against a new checkout. Review the profile, architecture, decision log, operations and enabled interface documents for consistent names and ownership.
- Verify LF and Git mode 100755 for both root wrappers with `git ls-files --stage -- install update`. Run Ruff lint and format checks, pytest and pytest-asyncio tests in the supported Python environment. Exercise an invalid config, bounded dependency outage, duplicate request and shutdown during active work where applicable.
- For a master change dry-run a minimal backend, a PostgreSQL/browser-session backend and a broker participant using each mode. Verify that the first gets only core docs, the second receives session/HTTP/database/asset contracts and the third receives the operator handoff. Remove a selected value, break a dependency, retain an inactive profile row and leave a placeholder unexpanded; each must fail validation.

## Real-host suite required in each product

Implement product-specific pytest host tests marked `host_preflight` and `host_smoke`. Lifecycle scripts invoke these under the selected venv against the selected local release with bounded deadlines. Run read-only probes or explicitly isolated disposable test resources. Expose a diagnostic command to rerun the same suites. Provide the results in install/update reports.

| Scenario | Observable evidence on each supported RHEL-family release |
| --- | --- |
| Clean host / versioned Python | From a fresh clone run only the documented install steps. With an older default and a qualifying versioned executable discover/select the latter, create one venv and start the expected unit. With none qualifying exit before provisioning. |
| Install rerun | Preserve config, credentials and durable state. Verify ownership, modes, SELinux access, unit identity, installed revision, journald redaction and actual first safe operation. |
| Update | Pull a real fast-forward change. Prove new updater code ran, unit reloaded when necessary, compatible schema applied and selected assets reached nginx. A no-change rerun remains healthy. |
| Migration fixtures | Exercise new default, inherited and intentionally empty values, comments, retired key, unambiguous rename, conflicting rename, missing secret, symlink and malformed file. Verify effective values, safe backups and permissions. |
| Interruption and recovery | Interrupt after pull and after a changed resource before restart. Retry, observe a single owed activation, check recorded revision and health. Simulate failed readiness and verify the documented recovery procedure. |
| Selected dependencies | Test allowed and denied operations with application credentials; verify timeout behavior and recovery. For browser UI verify the public HTTPS release, keyboard workflow and session lifecycle when enabled. |
| Reports | Check success and failure exit codes and summaries. Inject synthetic secret strings in failing paths and verify absence from console, journal and diagnostic output. |

Use disposable hosts for install/update fault injection. The product's routine production-host suite must stay bounded and safe for existing data.
