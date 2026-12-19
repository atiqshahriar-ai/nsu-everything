"""Validate the relevant process configuration without printing credentials."""

import argparse
import json

from app.core.config import Settings
from app.integrations.service import Vault
from psycopg.conninfo import conninfo_to_dict
from pydantic import ValidationError


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=["api", "worker", "demo"])
    args = parser.parse_args()
    try:
        settings = Settings()
        Vault(settings.credential_keys)
        if args.role in {"api", "demo"} and settings.database_url is None:
            raise ValueError("database_url")
        if args.role in {"worker", "demo"} and settings.worker_database_url is None:
            raise ValueError("worker_database_url")
        if args.role == "demo" and (not settings.demo_auth or settings.ai_provider != "synthetic"):
            raise ValueError("demo_mode")
        if settings.database_url and settings.worker_database_url:
            api = conninfo_to_dict(settings.database_url.get_secret_value())
            worker = conninfo_to_dict(settings.worker_database_url.get_secret_value())
            if api.get("user") == worker.get("user"):
                raise ValueError("database_roles")
    except ValidationError as error:
        print(
            json.dumps(
                {
                    "valid": False,
                    "invalid_fields": [
                        str(e["loc"][0]) if e["loc"] else "settings"
                        for e in error.errors(include_input=False)
                    ],
                }
            )
        )
        raise SystemExit(1) from None
    except Exception:
        print(json.dumps({"valid": False, "invalid_fields": ["selected_process_settings"]}))
        raise SystemExit(1) from None
    print(
        json.dumps(
            {
                "valid": True,
                "role": args.role,
                "environment": settings.environment,
                "demo": settings.demo_auth,
            }
        )
    )


if __name__ == "__main__":
    main()
