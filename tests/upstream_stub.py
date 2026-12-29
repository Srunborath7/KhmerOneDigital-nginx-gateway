"""Stand-in for every backend service in the gateway tests.

One copy runs per service container name (khmeronedigital-core-service, etc.),
with SERVICE_NAME set, and answers every request with what it received — so a
test can see which service a path reached and exactly what nginx forwarded.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

NAME = os.environ["SERVICE_NAME"]
PORT = int(os.environ.get("PORT", "8000"))


class Handler(BaseHTTPRequestHandler):
    def _reply(self, status, body, headers=None):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def _handle(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""

        if self.path.endswith("/force-401"):
            return self._reply(401, {"code": 401, "msg": "from service", "data": None})

        self._reply(200, {
            "service": NAME,
            "method": self.command,
            "path": self.path,
            "body_bytes": len(body),
            "headers": {k.lower(): v for k, v in self.headers.items()},
        })

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _handle

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
