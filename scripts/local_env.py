"""Create an ignored .env with random local passwords and an encryption key."""

import argparse
import base64
import os
import secrets
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db-port", default=55432, type=int)
    args = parser.parse_args()
    if not 1 <= args.db_port <= 65535:
        parser.error("Invalid database port")
    port = args.db_port
    admin, api, worker = (secrets.token_urlsafe(25) for _ in range(3))
    key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
    root = Path(__file__).resolve().parents[1]
    try:
        with os.fdopen(os.open(root / ".env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as handle:
            handle.write(f"""NSU_ENVIRONMENT=development
NSU_DATABASE_URL=postgresql://nsu_api:{api}@127.0.0.1:{port}/nsu_everything
NSU_WORKER_DATABASE_URL=postgresql://nsu_worker:{worker}@127.0.0.1:{port}/nsu_everything
NSU_ADMIN_DATABASE_URL=postgresql://postgres:{admin}@127.0.0.1:{port}/nsu_everything
NSU_CREDENTIAL_KEYS=["{key}"]
NSU_DEMO_AUTH=true
NSU_AI_PROVIDER=synthetic
NSU_DB_PORT={port}
POSTGRES_PASSWORD={admin}
NSU_API_DB_PASSWORD={api}
NSU_WORKER_DB_PASSWORD={worker}
""")
    except FileExistsError:
        parser.exit(1, "An .env file already exists. It was left intact.\n")
    print("Created the local development .env")


if __name__ == "__main__":
    main()
