"""Loopback-only synthetic snapshot service for independent backend demonstrations."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SNAPSHOT = {
    "source": "mock",
    "snapshot": {
        "version": 1,
        "source": "mock",
        "courses": [{"course_id": "fiction-01", "code": "DEMO201", "title": "Fictional Systems"}],
        "attendance": [{"course_id": "fiction-01", "attended": 8, "held": 10}],
    },
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/api/v1/snapshot":
            self.send_error(404)
            return
        payload = json.dumps(SNAPSHOT).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=5301)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535")
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"Fictional RDS3 snapshot on 127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
