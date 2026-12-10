# Database setup (host prerequisite)

> How to prepare the PostgreSQL account `tgagent` connects to. This is a **host
> prerequisite** (CLAUDE.md rule 9): the database and login user **already exist, with a
> password, before `install` runs**. `install.py`/`update.py` never create, alter, or drop
> the role/database and never set a password — they only **ask** for the password and store
> it as the `db-password` secret, then provision what tgagent owns *inside* the database
> (its schema, via `dbmigration.py`).

tgagent uses the **same PostgreSQL cluster** as the `jobsearcher` project. The connection
is over **TLS with full verification** (certificate **and** hostname), against a
**Let's Encrypt domain certificate**, on an **obfuscated (non-standard) port**.

## 1. Create the role and database (admin, once)

As a cluster superuser (`psql`), create tgagent's own login role and database. Choose a
strong password — this is the value `install` will later ask for and store as
`db-password`.

```sql
CREATE ROLE tgagent WITH LOGIN PASSWORD '<choose-a-strong-password>';
CREATE DATABASE tgagent OWNER tgagent;
-- tgagent owns its own schema; no extra GRANTs are needed for it to migrate and use its DB.
```

> **Unicode ctype recommended.** Create the database with UTF-8 encoding **and a Unicode-aware
> `LC_CTYPE`** (e.g. `C.utf8`, or any `*.UTF-8` locale — the usual default when the cluster's template
> is UTF-8) so that any future SQL that classifies or case-folds text (`[[:alnum:]]`, `lower()`) treats
> non-ASCII (Cyrillic) letters correctly rather than as ASCII-only. Hashtags themselves no longer
> depend on this — they are extracted from the Telegram source and **stored** verbatim by the collector
> (see `docs/DECISIONS.md`), not classified in SQL. Verify with
> `SELECT datctype FROM pg_database WHERE datname = 'tgagent';` (expect `C.utf8` or a `*.UTF-8` ctype).

Keep the password out of shell history (`psql` `\password tgagent` prompts instead of
echoing). This is the **only** thing about the account tgagent's tooling ever touches, and
only by asking for it.

### 1b. The web-admin panel's roles (host prerequisite)

The **web-admin panel** (`tgagent-web`, see [`WEB-ADMIN.md`](WEB-ADMIN.md)) runs on **this DB
host** and needs two things, both created outside this repo like the collector's account:

- A dedicated **read-only** login role for the panel's runtime — it only ever `SELECT`s the
  collected data:

  ```sql
  CREATE ROLE "tgagent-web" WITH LOGIN PASSWORD '<choose-a-strong-password>';
  GRANT CONNECT ON DATABASE tgagent TO "tgagent-web";
  \connect tgagent
  GRANT USAGE ON SCHEMA public TO "tgagent-web";
  GRANT SELECT ON ALL TABLES IN SCHEMA public TO "tgagent-web";
  -- so future collector tables are readable too:
  ALTER DEFAULT PRIVILEGES FOR ROLE tgagent IN SCHEMA public
      GRANT SELECT ON TABLES TO "tgagent-web";
  ```

- The existing **`tgagent` owner** role — the panel's `web-install` runs *web* schema migrations
  as this role (the read-only role cannot create tables). No web tables ship yet, so this is
  currently a wired no-op; when they arrive they will live in a dedicated `webadmin` schema owned
  by `tgagent`.

`web-install` **asks** for both passwords (echo off) and stores them `0400` as
`tgagent-web.db-password` and `tgagent-web.migration-db-password`; it never creates or alters a
role.

### Panel connects over loopback (no TLS)

The panel is co-located with PostgreSQL, so it connects on **`127.0.0.1:5432` with TLS off** —
the traffic never leaves the host. Allow it in `pg_hba.conf` (loopback, no `hostssl` needed):

```conf
# TYPE   DATABASE  USER         ADDRESS         METHOD
host     tgagent   tgagent-web  127.0.0.1/32    scram-sha-256
host     tgagent   tgagent      127.0.0.1/32    scram-sha-256
```

Reload after editing: `sudo systemctl reload postgresql`. (The collector, on its own remote host,
still connects over TLS per §§2–6 below.)

## 2. TLS certificate (Let's Encrypt, on the DB host)

The DB server presents a **domain-name certificate** so clients can verify both the
certificate chain and the hostname. Because it is a public-CA (Let's Encrypt) cert,
clients need **no `ca_cert`** — the system trust store already verifies it.

1. Point a DNS `A`/`AAAA` record for the DB's domain (e.g. `db.example.com`) at the host.
2. Obtain the cert (standalone or webroot, per your setup):

   ```sh
   sudo certbot certonly --standalone -d db.example.com
   # -> /etc/letsencrypt/live/db.example.com/{fullchain.pem,privkey.pem}
   ```

3. Let PostgreSQL read them. The `postgres` user must be able to read the **private key**
   (mode `0600`, owned `postgres`), so copy them into the data dir (or a dir postgres can
   read) rather than pointing straight at the root-only `live/` tree:

   ```sh
   sudo install -o postgres -g postgres -m 0644 \
     /etc/letsencrypt/live/db.example.com/fullchain.pem "$PGDATA/server.crt"
   sudo install -o postgres -g postgres -m 0600 \
     /etc/letsencrypt/live/db.example.com/privkey.pem  "$PGDATA/server.key"
   ```

   Automate this on renewal with a `certbot` deploy hook that re-copies and reloads
   PostgreSQL.

## 3. `postgresql.conf` — TLS on, obfuscated port

```conf
listen_addresses = '*'          # or the specific interface reachable by the app host
port = 5544                     # an OBFUSCATED (non-standard) port — record it for the app config
ssl = on
ssl_cert_file = 'server.crt'    # relative to PGDATA (from step 2)
ssl_key_file  = 'server.key'
```

Open the chosen port in the firewall to the app host only (e.g. `ufw allow from
<app-host-ip> to any port 5544 proto tcp`). Reload after editing: `sudo systemctl reload
postgresql`.

## 4. `pg_hba.conf` — require SSL for tgagent

Force SSL for tgagent's connections (`hostssl`, never plain `host`):

```conf
# TYPE     DATABASE  USER     ADDRESS            METHOD
hostssl    tgagent   tgagent  <app-host-ip>/32   scram-sha-256
```

Reload: `sudo systemctl reload postgresql`.

## 5. tgagent's `[postgres]` config

In `/etc/tgagent/tgagent.ini` (world-readable — **no password here**; that is the
`db-password` secret):

```ini
[postgres]
# host MUST be the certificate's domain (not an IP) — TLS verifies the hostname.
host = db.example.com
# the obfuscated port from postgresql.conf.
port = 5544
database = tgagent
user = tgagent
# TLS verifies the server cert AND hostname.
tls = true
# ca_cert: ONLY for a private/self-signed CA — a path to that CA's PEM. Leave BLANK for a
# public-CA cert (Let's Encrypt), which the system trust store already verifies. The CA
# cert is public, so a path may live here; the DB PASSWORD never does (it is a secret).
ca_cert =
# Optional resilience knobs (seconds). connect_timeout bounds a new connection's TCP/TLS
# handshake to this remote DB (default 15; asyncpg's own default is 60); command_timeout
# bounds a single query (default 30). The service also retries a transient connect blip
# within a poll and skips that pass with a concise warning if the DB stays briefly
# unreachable. Uncomment to override.
# connect_timeout = 15
# command_timeout = 30
```

`asyncpg` connects with the equivalent of `sslmode=verify-full`: it presents no client
certificate (the username + `db-password` secret is the credential) and rejects a
certificate whose chain or hostname does not check out.

## 6. Verify

From the app host, before installing tgagent:

```sh
psql "host=db.example.com port=5544 dbname=tgagent user=tgagent sslmode=verify-full"
# prompts for the password; a successful prompt-then-connect proves TLS + hostname verify.
```

Then `sudo ./install` will ask for the same password (echo off), store it `0400` as
`/etc/tgagent/tgagent.db-password`, and run the schema migrations.

## 7. MCP access for development (optional)

For DB introspection during development, tgagent reuses the shared cluster's PostgreSQL
**MCP server** (the same one `jobsearcher` uses). The pattern (see `.mcp.json` and
`.claude/settings.json`):

- `.mcp.json` commits only the server definition (`timeweb-1-mcp-postgres`) with the token
  as an **`${ENV_VAR}` reference** — never a literal token. It reuses the shared cluster's
  `TIMEWEB1_MCP_TOKEN`; set it on your machine (e.g. `setx TIMEWEB1_MCP_TOKEN …` on Windows)
  and approve the server once.
- `.claude/settings.json` pre-approves the server's **read-only** tools
  (list/describe/sample/read-query/explain…). **Mutating tools always prompt**, by design.
- `.claude/settings.local.json` (machine-local, gitignored) opts the server in
  (`{"enabledMcpjsonServers": ["timeweb-1-mcp-postgres"]}`).

Never commit a token, a password, or the DB private key.
