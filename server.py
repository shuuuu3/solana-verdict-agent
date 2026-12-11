"""Web server (stdlib only): serves the verdict-sheet UI and /api/verdict.

Run:  COINGECKO_API_KEY=... python3 server.py   (PORT env, default 8000)
Deploy: `web: python3 server.py` (Procfile) — Railway, Render, Fly, etc.
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.verdict import build_verdict, valid_mint
from cli import fetch, load_dotenv

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/verdict":
            mint = (parse_qs(parsed.query).get("token") or [""])[0].strip()
            if not valid_mint(mint):
                self._send(400, json.dumps(
                    {"error": "token must be a Solana mint address"}),
                    "application/json")
                return
            if not os.environ.get("COINGECKO_API_KEY"):
                self._send(500, json.dumps(
                    {"error": "server is missing COINGECKO_API_KEY"}),
                    "application/json")
                return
            try:
                cg, sol, calls = fetch(mint)
                sheet = build_verdict(mint, cg, sol)
                sheet["coingecko_calls"] = calls
                self._send(200, json.dumps(sheet), "application/json")
            except Exception as e:
                self._send(500, json.dumps({"error": "verdict failed: %s" % e}),
                           "application/json")
            return
        if parsed.path in ("/", "/index.html"):
            path = os.path.join(STATIC_DIR, "index.html")
            with open(path, "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
            return
        self._send(404, "not found", "text/plain")


def main():
    load_dotenv()
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print("solana-verdict-agent listening on :%d" % port)
    server.serve_forever()


if __name__ == "__main__":
    main()
