# Backend architecture and runtime

Design around the first observable operation. In product architecture document inputs, outputs, ownership of state, trust boundaries, normal data flow, partial failure, cancellation and restart. Name the component responsible at each step. Keep future proposals and open decisions identifiable. For each material decision record date, context, choice, consequences, verification and any superseded entry.

## Repository and process

Use a typed Python 3.13+ package under `src/`, a `pyproject.toml`, tests, nonsecret config examples, systemd unit, root install/update wrappers and their implementations. Use one `VERSION` source for packaging, logs, health metadata and reports. Declare directly imported dependencies and minimum compatible versions. Preserve explicit compatibility constraints such as Telethon 1.x. Ruff covers lint and formatting; use pytest and pytest-asyncio for behavior at async boundaries.

Use one asyncio entry point to parse and validate configuration, initialize selected resources, install signal handlers, start supervised work, wait for shutdown and close resources in reverse order. Keep domain logic independent of transports. Share expensive pools and clients per process. Separate job descriptors (ID, display name, capabilities) from runtime objects so listing supported jobs never connects to an external service. Keep one authoritative registration and reject duplicate identities.

For polling, make waits interruptible and cap concurrency. For event-driven jobs, unregister handlers and drain work on shutdown. Contain a recoverable job failure to that job, back off transient failure with bounded jitter, and surface terminal failures. Bound every network, pool, queue and drain wait. SIGTERM/SIGINT should stop admission, finish or checkpoint in-flight work, cancel remaining tasks, close resources and exit within the unit stop timeout. Test a signal during idle wait, active work and dependency outage.

## State and observability

For repeated input, choose a stable operation ID, deduplication boundary and checkpoint policy. Commit progress after durable effects. For observed objects, distinguish summaries from complete records, preserve prior fields on partial observations and compare canonical business fields for meaningful revisions. Use explicit UTC timestamps and documented product timezones for calendar boundaries. Never equate an empty event stream with a dead worker. Track service liveness, dependency readiness, per-job last heartbeat, last data arrival and last successful operation separately.

For long operations expose a stable request ID, status and progress so clients can reattach. Persist pending work when delivery must survive restart. For desired-state changes validate before apply, serialize conflicting writers and read back actual state. Report generation or content hash for drift; use a small heartbeat and fetch a full snapshot only when required. Validate a batch before mutating and report per-item outcomes for partial failures.

Emit structured events to journald with timestamps, severity, component, operation/request ID, elapsed time and outcome. Use concise classified errors and bounded messages. Redact credentials, cookies, tokens, request bodies and provider responses before logging. Test redaction on exception paths. Provide a config-check command used by both tooling and systemd. Write product-specific tests around successful operation, invalid configuration, retries, duplicate delivery, restart and clean shutdown.

## Configuration, logging and version contracts

Commit a secret-free `config.example.ini`. Use literal values with interpolation disabled. Resolve nonsecret settings from built-in defaults, then host INI, then product-prefixed `SECTION__KEY` environment overrides. Document the effective precedence, type, range, unit and reload behavior of each selected key. Report an invalid whole file as a configuration error (exit 78) and arrange systemd restart policy to avoid a crash loop. A cosmetic setting may use a documented fallback and one warning; reject invalid settings that affect identity, access or data integrity.

Write one JSON object per line to stdout with UTC timestamp, level, service, component, event, and sanitized exception context when present. Share the same formatter across entry points. Keep the provisioning import path standard-library-only until the venv exists. Isolate filesystem, environment and clock in ordinary tests; reserve actual host access for explicitly marked suites.

Use semantic versions in the root `VERSION`. Change the version with the behavior: major for incompatible changes, minor for compatible features and patch for fixes. A readiness notification, when used with a notify-type unit, follows successful startup checks. On shutdown tell systemd the service is stopping before draining tasks.
