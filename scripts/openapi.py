"""Generate the OpenAPI artifact from the default deployment-independent app."""

import argparse
import json
from pathlib import Path

from app.core.config import Settings
from app.main import create_app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    path = Path(__file__).resolve().parents[1] / "contracts" / "openapi.json"
    rendered = json.dumps(create_app(Settings(_env_file=None)).openapi(), indent=2, ensure_ascii=False) + "\n"
    if args.check:
        if not path.exists() or path.read_text() != rendered:
            parser.exit(1, "OpenAPI changed. Run python -m scripts.openapi.\n")
    else:
        path.write_text(rendered)


if __name__ == "__main__":
    main()
