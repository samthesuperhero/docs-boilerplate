# Plain browser frontend

Generate `docs/FRONTEND.md` for the selected browser experience. Record routes, initial user operation, supported inputs/viewports, data source, authorization mode and publication path. Use semantic HTML, CSS and JavaScript modules. The backend deployment publishes checked-in `frontend/public` or deterministically generated `frontend/dist` to a versioned nginx-readable directory, verifies the asset inventory, and atomically switches the active release. Keep frontend build dependencies out of the running backend environment. Roll back assets together with compatible API changes.

nginx terminates HTTPS, serves only published assets and proxies selected API/socket locations to the backend. Configure socket upgrade forwarding only when selected. Route SPA navigation to the entry page while preserving real API and missing-asset errors. Revalidate HTML and stable asset names; reserve immutable caching for content-hashed assets. Validate nginx config before reload and verify TLS, MIME types, cache behavior and asset availability as served. Document certificate issuance/renewal responsibility and SELinux file contexts.

For session-based access the backend owns login, logout, expiry and revocation. Use a vetted password hashing scheme with per-user salts when local passwords are selected. Protect cookie integrity, use Secure/HttpOnly and an appropriate SameSite policy. Verify origin and CSRF protection for state changes. Rate-limit login and avoid account enumeration. Recheck server-side access on each request and socket. Document first-user bootstrap, recovery and how to revoke access without logging credentials.

## Essential UI and test guidance added for new projects

Define each view's loading, empty, ready, validation-error, access-denied and recoverable offline states where applicable. Preserve entered data on recoverable failures. Explain retry and pending actions, and guard duplicate submissions. Render untrusted data as text. A hidden button is presentation; authorize the operation in the backend.

Use labels and error associations, logical heading levels, visible keyboard focus and meaningful controls. Keep focus predictable after navigation, dialogs and failed submissions. Make status updates perceivable without relying on color. Check small-screen reflow, zoom, keyboard-only navigation, and a screen-reader pass on the first operation. Exercise the served release in a browser, including stale cache, deep link reload, API failure and session expiry where selected.
