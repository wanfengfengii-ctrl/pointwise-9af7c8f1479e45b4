import argparse
from http.server import HTTPServer
from pathlib import Path

from issue.http import build_request_handler, initialize_workspace


def main():
    parser = argparse.ArgumentParser(description="Run the workshop HTTP service")
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--host", choices=("127.0.0.1",), default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    options = parser.parse_args()
    workspace = initialize_workspace(options.workspace)

    class ReadyHandler(build_request_handler(workspace)):
        def do_GET(self):
            if self.path == "/health":
                self._reply(200, {"status": "ready"})
            else:
                self._reply(404, {"error": "not_found"})

    with HTTPServer((options.host, options.port), ReadyHandler) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
