# Deployment and data operations

## Local environment

Install Python 3.12, uv, Node 22.12 or newer and PostgreSQL 16. For Compose, install Docker with the Compose plugin and enough storage to unpack both runtime images.

```sh
scripts/fullstack.sh up
scripts/fullstack.sh down
```

The Compose command starts PostgreSQL, FastAPI, the worker and nginx serving the Vite production build at `http://127.0.0.1:5173`. It provisions a local database on first start and seeds fictional accounts if absent. The demo uses synthetic AI and runs the fictional RDS3 source on the worker container’s loopback. Shutdown keeps the database volume.

For native startup create an empty, isolated development database and generate a local `.env`. Adjust the three database DSNs to that instance and use different API and worker logins.

```sh
python -m scripts.local_env
uv sync --locked
npm ci --prefix frontend
PYTHONPATH=backend uv run --locked python -m scripts.dev migrate
scripts/fullstack.sh native
```

Native mode runs a loopback API on 5310, a synthetic worker, the loopback fictional RDS3 server and Vite on 5173. Control-C shuts down the four processes. The database is managed separately. Use the config command when provisioning the native environment. Use a fresh isolated database for a deliberate demo reset. Publishing or sharing private records through the demo configuration is outside the approved design.

## Hosted topology

Use one HTTPS frontend origin with a reverse proxy for `/api/v1`, or permit one explicit CORS frontend origin on the API. Build the frontend with only public Supabase configuration. Route SPA navigation to `index.html`, including both OAuth callback pages. Host FastAPI and the worker as separate services from the same release commit. Restrict database connectivity and use dedicated, TLS-verified roles. Configure ingress limits around the API and disable access logging of bearer tokens. Never store a provider token in a URL.

Apply migrations using the operator credential before updating the API or worker. Use independent secrets for the API and worker connection strings, a shared rotation-managed Fernet key ring and a real Supabase issuer. After rollout verify `/health`, `/ready`, a new worker job and a two-user authorization smoke. Enable approved providers individually. [Live Setup Guide](LIVE_SETUP_GUIDE.md)

## Backup, restore and rollback

- Export only to approved encrypted storage. Use a migration/admin DSN via libpq secure configuration. For a schema backup, set `PGSERVICE` to the operator's protected connection profile and use `pg_dump --format=custom --schema=nsu --file=nsu.dump`. Retain the migration history, app checkpoint and encryption keys through the organization's retention process.
- Restore into an isolated PostgreSQL 16 database using `pg_restore --exit-on-error --no-owner --dbname=TARGET nsu.dump`. Provision required roles and grants before acceptance. Hosting-level policies for Supabase Auth, config and stored secrets are separate. Verify owner separation and a cached dashboard before bringing restored data online.
- Take and test a backup before an irreversible migration. Prefer rolling the code back to a tagged compatible checkpoint while retaining additive schema migrations. If a schema downgrade is necessary, restore the tested backup into an isolated database before cutover. Do not drop a live schema to retry a migration.
- Verify a portable release using `sha256sum -c SHA256SUMS.txt`, `git clone NSU_Everything_FullStack_v2.bundle nsu-everything`, and `git -C nsu-everything fsck --full`.
