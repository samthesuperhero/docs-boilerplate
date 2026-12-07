# {{PROJECT_NAME}} frontend specification

> **Optional `browser_ui` profile.** The frontend uses {{FRONTEND_FRAMEWORK}}. Retain this document only when `browser_ui=true`; WebSockets alone do not select it. The backend owns the API, WebSockets, browser sessions, and authorization. Backend behavior is governed by [CONTRACTS.md](CONTRACTS.md); production host rules are in [DEPLOYMENT.md](DEPLOYMENT.md).

## 1. Technology and project shape

Record the selected framework, `browser_ui.mode`, TypeScript/JavaScript policy, styling, routing, state management, test runner, and supported browsers. Select exactly one static mode:

| Mode | Commands and dependencies | Source/output | Production behavior |
| --- | --- | --- | --- |
| `static-no-build` | No package manager, npm, install, build, dev command, or renderer process | Checked-in source `{{FRONTEND_SOURCE_DIR}}`; publishable files `{{FRONTEND_BUILD_DIR}}`, default `frontend/public` | nginx serves real files/directory indexes; deep links must correspond to actual files/directories; absent assets are 404 |
| `bundled` | `{{FRONTEND_PACKAGE_MANAGER}}`, locked install `{{FRONTEND_INSTALL_COMMAND}}`, local development `{{FRONTEND_DEV_COMMAND}}`, production build `{{FRONTEND_BUILD_COMMAND}}` | Source `{{FRONTEND_SOURCE_DIR}}`; generated static output `{{FRONTEND_BUILD_DIR}}`, default `frontend/dist` | Build once as the backend deployer in the staged source; nginx serves the immutable output, with SPA fallback only for documented client routes |

For both modes, source and output are independent paths resolved from the same staged backend release root, never from the control checkout or from one another. The staged source is the working directory for any bundled command; the resolved output must remain contained beneath that source without applying its prefix twice. Reject unsupported path grammar, shell syntax, secrets, unapproved executables, or output/source collisions before execution. Do not copy the entire source directory indiscriminately: publish only the selected output subtree and review its file manifest.

In static-no-build mode, package-manager/command placeholders are dormant and their sections/examples are removed rather than replaced with empty commands or inherited npm defaults.

Public origin is `{{PUBLIC_BASE_URL}}`; API prefix is `{{API_PREFIX}}`.
<!-- guard:frontend-ws-path -->
When WebSockets are also enabled, the browser path is `{{WS_PATH}}` on backend HTTP.
<!-- endguard:frontend-ws-path -->

## 2. UI architecture

Keep these concerns separable regardless of framework:

- **API client:** base URL, credentials, timeouts, typed response parsing, error normalization, download handling, and authentication expiry.
- **Server state:** query/cache lifecycle, invalidation, retries, stale status, and snapshot merging.
- **UI state:** selected route/resource, dialogs, form state, presentation filters, and ephemeral notifications.
- **Stream state:** connection generation, subscription scope, heartbeat freshness, reconnect attempts, and cleanup.
- **Authorization model:** server-provided permissions and available actions. Hiding UI is convenience, never security.
- **Design system:** typography, spacing, semantic colors, responsive layout, focus, validation, and reusable accessible components.

Use server-provided catalogs/navigation where multi-tenant or multi-job visibility is dynamic. A stale client selection falls back to a permitted default. Storage/table names and other server-only implementation details never appear in browser models.

> **Caution — final review #5, N15 (unresolved):** request-generation guards and logout cleanup do not by themselves prevent one account's private data appearing for another. Bind cached queries, last-known/stale data, drafts, return context, and delayed callbacks to a session/tenant generation; clear or segregate them before rendering after logout, principal change, or scope loss. The acceptance case holds account A's response, switches to account B at the same route, then releases A's response while B is waiting or offline and requires A's data never to render.

## 3. HTTP behavior

Every request path handles loading, success with data, success with an empty result, validation failure, authentication failure, authorization failure, dependency outage, timeout, cancellation, and unexpected response shape.

Requirements:

- Use UTF-8 JSON and the stable `{error:{code,message,details}}` envelope from the application or managed proxy. For every response—including downloads—first inspect HTTP status and the parsed `Content-Type`; never select a parser from the request's hoped-for success type. Show a useful human message while retaining safe machine/correlation details.
- Treat only `application/json` or an explicitly documented `+json` media type as JSON. Parse in a bounded `try` path and validate the success/error schema. A wrong media type, HTML/plain-text body, empty body where content is required, truncated JSON, or schema mismatch becomes a local safe `transport_error` with the actual status and a stable user-visible message. Never inject or log the raw body. In particular, 413 means the upload was rejected for size, while 502/503/504 show temporary service unavailability even if an intermediary emitted HTML.
- Set an explicit timeout and cancel obsolete requests when a newer selection supersedes them. Ignore late responses from an earlier request generation. API requests use `redirect: "error"` (or equivalent manual validation); an unexpected redirect, cross-origin final URL, or HTML login/SPA page is a transport failure, not an API success. Construct the bare API prefix and slash-prefixed paths exactly without relying on redirect normalization.
- Retry only idempotent operations and transient statuses/errors with bounded exponential backoff and jitter. Do not retry validation, authentication, authorization, or conflict loops automatically.
- On authentication expiry, stop authenticated polling/streaming, preserve safe return context, and present login. Never repeatedly retry a failing credential.
- Parse successful payloads against the shared contract and expected success media type; handle 204 explicitly. Empty collections remain empty collections; null and absent retain their documented meanings.
- Binary downloads validate the declared success content type/disposition and stream within a memory bound. On non-2xx, use the JSON error envelope only when the response is actually JSON; otherwise use the same safe unparseable-body normalization as other requests. A 2xx HTML error/SPA page is not a downloaded export. Avoid leaking credential-bearing URLs into logs or persistent browser state.
- Forms validate on both client and server. Client validation improves feedback and never replaces bounded server validation.
- Do not create unhandled promise rejections. Global handlers are a backstop, not a substitute for local error states.

## 4. Authentication and authorization

Use the backend’s resolved `browser_ui.session_mode` with an HttpOnly, Secure, SameSite cookie such as {{SESSION_COOKIE_NAME}}. Opaque mode has no signing key, keyring, or retirement ledger; signed mode uses the backend’s protected keyring plus independent monotonic retirement ledger. Both models use the server-side revocation registry and deadlines in [SECURITY.md](SECURITY.md). Browser JavaScript must not need to read the session credential. Login/logout/session-expiry states are explicit, and every backend API enforces authorization independently of the UI.

On logout, immediately stop authenticated polling/streaming and close client sockets, then send the CSRF-protected `POST /logout`. Report completed remote logout only after the server confirms durable revocation and clears the cookie. An ambiguous/failed response leaves a visible “server revocation unconfirmed” state with a bounded retry path; deleting a local cookie or rendering a login page alone must not claim that another copy was invalidated. A 401 or server close after revocation returns to a clean logged-out state without reconnect loops.

Apply Content Security Policy and XSS-safe rendering. Treat all external strings as untrusted; avoid unsafe HTML injection, dynamic code evaluation, and untrusted URL schemes. CSRF protection is required for cookie-authenticated state-changing requests according to the chosen SameSite/token strategy.

Render only actions the server says are available, but expect the server to enforce permission independently. A 401 is not a 403, and an anti-enumeration 400/404 policy must not be “fixed” in the UI to reveal resource existence. Authorization revocation while a view is open must produce a clean disabled/logged-out state rather than continuous failing requests.

## 5. State semantics

Represent at least:

- `loading`: no usable current value yet;
- `current`: fresh data with a known observation time;
- `stale`: last-known data retained explicitly while refresh is overdue;
- `empty`: successful query with no items;
- `unknown`: not reported or not derivable;
- `degraded`: some dependencies/functions failed;
- `disconnected`: live transport unavailable;
- `error`: request or processing failed.

Never collapse unknown, false, zero, empty, and null. In snapshot patches, an omitted field means “not supplied” and normally preserves prior state; explicit null means “cleared/unknown” only when the contract says so. A false value must survive serialization and merging.

Realtime rates, handshake ages, connection badges, and similar “now” values become unknown/dashed when their source is offline. Do not display a frozen nonzero rate as current traffic. Last-known configuration may remain visible with a clear stale/offline label.

## 6. WebSocket lifecycle

When `websockets.client_mode=browser_cookie`, the client implements a state machine rather than a single `onclose` callback. A `native_bearer` profile has no browser WebSocket client or lifecycle: browser JavaScript cannot add the required arbitrary Authorization header, and a UI coexisting with native-only WS must not open that socket.

1. Authenticate the handshake through the existing session and connect only to the contract's allowed public origin. Expect denied origins or credentials to fail before upgrade without an automatic retry loop.
2. Select and validate the subscription scope. Reconnect to change a scope fixed at handshake.
3. Assign a monotonically increasing connection generation/token to each socket. All callbacks check that they still belong to the active generation.
4. Track the server-issued stream ID, epoch, and revision. Process `snapshot_started`, snapshot pages, deltas, heartbeat, and `ready` by envelope type/schema; the view is not current until the snapshot and its complete base-linked delta chain finish at `ready`.
5. Track last-valid-message time separately from transport open state. Display connected/degraded/disconnected honestly.
6. On deliberate close, mark that specific socket/generation deliberate before closing it. An old socket’s asynchronous close event must not schedule a phantom reconnect for a replacement.
7. On unexpected loss, reconnect with capped exponential backoff and jitter. Cancel pending reconnect timers on teardown, logout, or scope change.
8. Re-check auth on failure. Do not hot-loop on 401/403/permanent handshake rejection.
9. On reconnect, present the last applied epoch/revision. Accept replay only when each delta's `base_revision` equals the last applied revision; otherwise discard the partial stream and obtain a full snapshot. If using HTTP for that snapshot, send the server-issued stream ID and exact revision R and treat 409 `revision_unavailable` as a retryable resync, never as permission to merge an unrelated current response.
10. Buffer concurrent deltas only for the active stream/generation and within the contract's queue bounds. A gap, epoch/scope mismatch, overflow, or 1013 slow-client close discards buffered/partial state and starts bounded full resynchronization; never skip a delta and present the result as current.
11. Remove listeners, timers, and subscriptions on component/application teardown.

The server may send heartbeats and application events on one connection; dispatch by message type. A heartbeat confirms only its documented scope. It does not prove every dependency or remote agent is healthy.

> **Caution — final review #5, A07/A06 (partial, unresolved):** although this section is scoped to `browser_cookie`, generic frontend verification and testing assertions still require browser reconnect behavior for a native-bearer-plus-UI render, and cookie-session socket closure can also survive. Do not add a browser socket or accept cookie authentication to satisfy them. Retain native handshake tests and ordinary HTTP session checks; browser-socket reconnect/revocation assertions apply only to `browser_cookie`.

## 7. Desired, actual, and batch operations

For configuration apply workflows:

- Label desired edits separately from last reported actual state.
- Avoid optimistic success for operations whose result must be observed remotely. Show pending, then render the post-apply actual snapshot returned by the backend.
- Preserve last-known actual state during offline periods and identify drift between desired and actual generation/hash and freshly verified content. Display controller-repair-pending versus `drift_repair_required` operator state; a matching generation/hash alone never renders drifted content as healthy.
- For a shared full form, retain the revision loaded with the form and submit it as `expected_revision` or the route’s strong `If-Match` precondition. On a stale-write response retain unsaved input, fetch the current revision and offer an explicit rebase/merge. A newly confirmed edit gets a new key and base. A transport retry of the original intent keeps its original key, base and payload. If its result body expired, use authorized status lookup.
- Refresh full state on initial load, explicit refresh, and reconnect when required; use small heartbeats for liveness between snapshots.

For batch actions:

- Show requested, succeeded, failed, and unchanged counts plus per-item errors.
- Distinguish partial item success from whole-batch validation/apply failure.
- Do not mirror unconfirmed items into the UI as successful. Reconcile successful results with the authoritative snapshot.
- Confirm destructive deletion, credential rotation, replacement, and operations that interrupt connectivity. State whether already-desired/no-op items count as success.
- Prevent duplicate submissions while an operation is pending unless the server contract provides idempotency keys.

## 8. Accessibility and responsive behavior

Target WCAG 2.2 AA where applicable:

- Semantic landmarks, headings, buttons, links, forms, tables, and dialogs.
- Complete keyboard operation, logical tab order, visible focus, accessible names, and no keyboard traps.
- Programmatic labels, descriptions, required state, and error associations. Move focus deliberately after dialog/open/error transitions.
- Announce important asynchronous status changes without flooding live regions on every heartbeat.
- Sufficient contrast; never rely on color alone for health, drift, success, or failure.
- Respect reduced motion and user font scaling. Animations are not required to understand state.
- Responsive layouts work on phone, tablet, desktop, zoomed text, and long localized/content strings. Tables have an accessible small-screen strategy.
- Downloads, copy-credential, and rotation actions have accessible feedback and do not unexpectedly expose secrets.

Localize user-facing prose and format dates using {{TIMEZONE}} while preserving raw machine values for sorting/export. An unparseable display value degrades safely rather than breaking a whole view.

## 9. Build, caching, and deployment

<!-- guard:frontend-bundled-development -->
Bundled development may use `{{FRONTEND_DEV_COMMAND}}` with an explicit proxy to {{BACKEND_BIND_HOST}}:{{BACKEND_PORT}}. No development server is part of production.
<!-- endguard:frontend-bundled-development -->

Production static output is published to {{FRONTEND_DOCUMENT_ROOT}} and selected by nginx at {{NGINX_SITE_FILE}}.

- **Static no-build:** validate and copy the checked-in `frontend/public` manifest without running npm or substituting a build command. Require `index.html` only for the root route; support deep links with actual HTML files or directory indexes. Use `try_files $uri $uri/ =404`, not SPA fallback.
- **Bundled:** run install/build in the resolved staged source, verify the output manifest and entrypoint, then atomically publish `frontend/dist`. Put fingerprinted assets beneath `/assets/`; an absent asset must return 404 rather than HTML. Each publication merges all hashed assets needed by every HTML release publicly served within the declared browser compatibility window, including the newer release being rolled back from, and verifies that identical paths have identical bytes so an existing tab can still load its lazy chunks. Use `/index.html` fallback only for GET/HEAD HTML navigations on explicitly enumerated client-side routes, never for missing files or arbitrary requests.

All publication uses the staged backend release and an atomic switch; nginx never sees partially copied assets. A failed static build/publication preserves the previous static release and pending debt. Bundled publication retains hashed asset coverage for every publicly served release within the full declared compatibility window, not merely old directories inaccessible under the active root. Rollback selects the rollback target's HTML through a newly sealed merged catalog that also contains the rolled-back-from release's assets; it never merely repoints nginx to the target's older asset root. The complete merged-catalog and nginx algorithms are authoritative in [DEPLOYMENT.md](DEPLOYMENT.md).

- Content-hashed immutable assets may use long-lived `Cache-Control: immutable` caching only after the merged-catalog identity check proves that a URL cannot change bytes. Apply it to successful/content-validated responses without `always`; a miss uses a dedicated `404 Cache-Control: no-store` response. Verify 200, 304, and 404 headers and republish a formerly missing URL through a real cache.
- Static HTML and non-hashed assets must revalidate (`Cache-Control: no-cache`).

> **Cautions — final review #5 (unresolved):**
> - **N10:** nginx's ordinary file ETag uses modification time and length, so revalidation can return 304 after a same-length/same-mtime content change or rollback. `no-cache` alone does not guarantee new bytes. Use distinct content-aware validators/versioned URLs or an explicit mutable-entry policy; test the bytes seen by a real client for two such versions.
> - **A16:** no-build missing responses currently conflict over `no-cache ... always` versus `no-store`, and bundled deep-link fallback HTML lacks an explicit revalidation header. Do not apply one cache assertion to both modes or reject a healthy no-build site. Reconcile and test 200, conditional, missing, and deep-link responses through real nginx.
> - **A14:** retaining old/new HTML and chunks does not make their API/WS mutations compatible. Define the supported mixed-version window or a pre-write version check with input-preserving safe refresh. Exercise a real write by client A after upgrade and client B after rollback, preserving idempotency and unsaved input.
- Locations that declare their own `add_header` reassert required security headers because nginx inheritance changes.
- API responses are not accidentally cached by static asset rules. Sensitive downloads and authenticated responses use appropriate private/no-store policy.
- Source maps, template source, and development diagnostics are not publicly exposed unless intentionally reviewed.

## 10. Frontend verification

Use the instantiated project’s tools to cover:

- API success, empty, malformed, timeout, retry, cancellation, late-response, 401, JSON error-envelope, HTML error, empty error, wrong-content-type, and unexpected-redirect paths.
- Through the real nginx path, an oversized upload, unavailable backend, bare API prefix, and missing asset produce the declared status/MIME and a stable user-visible failure without raw HTML injection or an unhandled rejection.
- Auth expiry, permission changes, CSRF/XSS protections, safe credential display, and a copied-session logout case with server confirmation versus revocation-unconfirmed handling.
- Snapshot omitted/null/false semantics and stale/offline rendering.
- WebSocket initial state, exact-revision snapshot with a concurrent delta, base-chain gap recovery, denied origin, slow-client overflow, deliberate replacement, stale close events, reconnect backoff, logout cleanup, and permanent handshake failure.
- Desired/actual/drift states and all-or-nothing versus partial batch results.
- Keyboard, screen-reader semantics, focus, contrast, reduced motion, responsive layouts, and long content.
- Production output served through the real nginx path, including caching, selected API, optional WebSocket, and optional downloads.
- For the selected static mode, a valid deep link and an absent `/assets/` asset: no-build resolves a real file/directory and returns 404 for absent content; bundled SPA falls back only for enumerated GET/HEAD HTML navigations and never for an absent asset.
- Open a bundled page, deploy a different build, then request that open page's old lazy chunk through nginx. Require the exact old bytes and JavaScript MIME type throughout the compatibility window; a nonexistent asset returns a true non-HTML 404. Also prove a same-path/different-bytes catalog collision blocks publication. Separately open a tab on the newer build without loading one lazy route, roll back to the prior build, then navigate to that route in the same tab. Require the previously unfetched newer chunk's exact bytes/MIME from the rollback catalog's target-plus-rolled-back-from union, with no HTML fallback.
- A static-no-build release with npm and the package manager deliberately unavailable; assert zero install/build/dev subprocesses and no package lock requirement.

A compile, successful build, or import check alone is not end-to-end verification. Exercise the real browser or HTTP flows against the selected backend contract before release.
