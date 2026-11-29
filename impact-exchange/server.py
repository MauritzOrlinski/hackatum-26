#!/usr/bin/env python3
"""Impact Exchange: a donation order book for employee-directed giving.

    python3 server.py            # http://127.0.0.1:8000, seeds demo data on first run
    python3 server.py --reset    # wipe the database and re-seed
    python3 server.py --port 9000

Standard library only (Python 3.9+): no pip install needed.
"""
from __future__ import annotations

import argparse
import json
import math
import mimetypes
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from app.api import Raw, build_routes
from app.db import Database
from app.seed import seed
from app.service import Service, ServiceError

ROOT = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(ROOT, "static")
QUIET = ("/api/market", "/api/tape", "/api/projects/", "/api/me", "/static/")
MAX_BODY = 5_000_000  # bytes; a solar check with thousands of detections is well below this


def clean(obj):
    """JSON has no Infinity/NaN; turn them into null."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    return obj


def make_handler(routes):
    class Handler(BaseHTTPRequestHandler):
        server_version = "ImpactExchange/0.1"

        def log_message(self, fmt, *args):
            if self.command == "GET" and self.path.startswith(QUIET):
                return
            sys.stderr.write("%s - %s\n" % (self.log_date_time_string(), fmt % args))

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

        def _handle(self, method):
            url = urlparse(self.path)
            if url.path.startswith("/api/"):
                return self._api(method, url)
            if method != "GET":
                return self._json(405, {"error": "Method not allowed"})
            return self._static(url.path)

        def _api(self, method, url):
            query = {k: v[-1] for k, v in parse_qs(url.query).items()}
            who = self.headers.get("X-User") or query.get("as")
            user_id = int(who) if who and str(who).isdigit() else None
            body = {}
            if method == "POST":
                length = int(self.headers.get("Content-Length") or 0)
                if length > MAX_BODY:
                    return self._json(413, {"error": "Request too large."})
                if length:
                    try:
                        body = json.loads(self.rfile.read(length) or b"{}")
                    except ValueError:
                        return self._json(400, {"error": "Invalid JSON body."})
                if not isinstance(body, dict):
                    return self._json(400, {"error": "JSON body must be an object."})
            for route_method, pattern, fn in routes:
                if route_method != method:
                    continue
                match = pattern.match(url.path)
                if not match:
                    continue
                try:
                    result = fn(match, query, body, user_id)
                except ServiceError as err:
                    return self._json(err.status, {"error": str(err)})
                except Exception:
                    traceback.print_exc()
                    return self._json(500, {"error": "Internal error. See the server log."})
                if isinstance(result, Raw):
                    return self._raw(200, result.body.encode("utf-8"), result.content_type, result.filename)
                return self._json(200, result)
            return self._json(404, {"error": "Not found"})

        def _json(self, status, payload):
            data = json.dumps(clean(payload), allow_nan=False).encode("utf-8")
            self._raw(status, data, "application/json; charset=utf-8")

        def _raw(self, status, data, content_type, filename=None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(data)

        def _static(self, path):
            if path in ("/", "/index.html"):
                path = "/static/index.html"
            if not path.startswith("/static/"):
                return self._json(404, {"error": "Not found"})
            full = os.path.realpath(os.path.join(STATIC, path[len("/static/"):]))
            if not full.startswith(os.path.realpath(STATIC) + os.sep) or not os.path.isfile(full):
                return self._json(404, {"error": "Not found"})
            content_type = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if full.endswith(".js"):
                content_type = "text/javascript; charset=utf-8"
            elif full.endswith((".css", ".html")):
                content_type += "; charset=utf-8"
            with open(full, "rb") as fh:
                self._raw(200, fh.read(), content_type)

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    parser.add_argument("--db", default=os.path.join(ROOT, "data", "exchange.db"))
    parser.add_argument("--reset", action="store_true", help="delete the database and re-seed demo data")
    args = parser.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.db)), exist_ok=True)
    if args.reset and os.path.exists(args.db):
        os.remove(args.db)
    fresh = not os.path.exists(args.db)
    db = Database(args.db)
    db.init_schema()
    service = Service(db)
    if fresh:
        seed(service)
        print("Seeded demo data.")

    httpd = ThreadingHTTPServer((args.host, args.port), make_handler(build_routes(service)))
    httpd.daemon_threads = True
    print(f"Impact Exchange running on http://{args.host}:{args.port}  (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
