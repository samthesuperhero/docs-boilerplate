# {{project_name}} deployment profile

Deliverable: {{deliverable}}
First product operation: {{first_operation}}
Backend unit: `{{service_id}}.service`
Process layout: {{process_layout}}
Supported RHEL-family releases: {{target_releases}}

One backend deployment owns its virtual environment, systemd service, installation and updates.

| Interface | Ownership |
| --- | --- |
| Local runtime | Backend service |
<!-- if listener -->
| HTTP listener | Backend aiohttp application |
<!-- end -->
<!-- if client -->
| Outbound HTTP | Backend aiohttp client session |
<!-- end -->
<!-- if sockets -->
| WebSockets | Backend listener and shutdown handler |
<!-- end -->
<!-- if storage -->
| PostgreSQL | Backend asyncpg pool and versioned SQL migrations |
<!-- end -->
<!-- if browser -->
| Browser assets | Backend release published for nginx |
<!-- end -->
<!-- if ai -->
| Model inference | External provider via backend HTTP client |
<!-- end -->
<!-- if bot -->
| Telegram bot | Token-only HTTP Bot API |
<!-- end -->
<!-- if identity -->
| Telegram user identity | Backend-owned Telethon 1.x session |
<!-- end -->
<!-- if diagnostics -->
| Deep diagnostics | Protected, time-limited diagnostic output |
<!-- end -->
<!-- if webhook -->
Telegram updates enter through a protected backend webhook.
<!-- end -->
<!-- if polling -->
The backend polls Telegram for bot updates.
<!-- end -->
<!-- if public_assets -->
Publish the checked-in `frontend/public` tree.
<!-- end -->
<!-- if built_assets -->
Publish the generated `frontend/dist` tree.
<!-- end -->
<!-- if public_ui -->
The browser site serves public content.
<!-- end -->
<!-- if session -->
Browser sessions are issued and verified by the backend.
<!-- end -->
<!-- if broker -->

## Broker handoff

Service messaging choices: {{broker_modes}}
<!-- end -->
<!-- if commands -->
Durable commands and events use correlated, idempotent delivery.
<!-- end -->
<!-- if rpc -->
Bounded RPC uses a reply route, correlation identifier and caller deadline.
<!-- end -->
