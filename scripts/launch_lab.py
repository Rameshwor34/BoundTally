"""Entry point of the self-contained BoundTally lab zipapp."""

import argparse
import mimetypes
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from zipfile import ZipFile

TYPES = {
    ".mjs": "text/javascript",
    ".js": "text/javascript",
    ".wasm": "application/wasm",
    ".py": "text/plain",
    ".json": "application/json",
}


class Lab(BaseHTTPRequestHandler):
    timeout = 10

    def do_GET(self):
        name = urlsplit(self.path).path
        if self.headers.get_all("Host") != [f"127.0.0.1:{self.server.server_port}"]:
            return self.send_error(403)
        if name == "/":
            name = "/index.html"
        if name.endswith(".md"):
            name = name[:-3] + ".html"
        if not name.startswith("/") or "/" in name[1:] or "site" + name not in self.server.archive.namelist():
            return self.send_error(404)
        payload = self.server.archive.read("site" + name)
        mime = TYPES.get("." + name.rsplit(".", 1)[-1], mimetypes.guess_type(name)[0]) or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", mime + ("; charset=utf-8" if mime.startswith("text/") else ""))
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; "
            "font-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


def main():
    parser = argparse.ArgumentParser(description="Run the local BoundTally lab. Press Ctrl+C to stop.")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    with ZipFile(sys.argv[0]) as archive, ThreadingHTTPServer(("127.0.0.1", args.port), Lab) as server:
        server.archive = archive
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url, flush=True)
        print("BoundTally Lab is running locally. Press Ctrl+C to stop.", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
