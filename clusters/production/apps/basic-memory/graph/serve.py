"""Serve the graph page and the latest graph.json. Standard library only.

Two listeners, kept apart by the NetworkPolicy:
  :8080  read-only, reached through Traefik (behind Authelia)
         GET /            the page
         GET /graph.json  the latest data, 503 until the first upload
         GET /healthz
  :8081  upload, reached only by the generator job
         PUT /graph.json  replaces the data; the header X-Fingerprint says
                          which notes and code it was made from
         GET /fingerprint that header from the latest upload, empty without data

The data is kept in memory only. After a restart the page shows an error
until the generator has run again.
"""
import gzip
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = open(os.environ.get("PAGE_FILE", "/app/index.html"), "rb").read()
PAGE_GZ = gzip.compress(PAGE)
MAX_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", str(32 * 1024 * 1024)))
READ_PORT = int(os.environ.get("READ_PORT", "8080"))
UPLOAD_PORT = int(os.environ.get("UPLOAD_PORT", "8081"))

lock = threading.Lock()
data = {"raw": None, "gz": None, "generated": "", "fingerprint": ""}

SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    # The page is one file with inline script and style and loads nothing else.
    "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; "
                               "style-src 'unsafe-inline'; connect-src 'self'; "
                               "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
}


class Base(BaseHTTPRequestHandler):
    server_version = "memory-graph"
    sys_version = ""

    def log_message(self, fmt, *args):
        if self.path != "/healthz":
            print("%s %s" % (self.address_string(), fmt % args), flush=True)

    def reply(self, code, body, ctype="text/plain; charset=utf-8", gz=None):
        if gz is not None and "gzip" in self.headers.get("Accept-Encoding", ""):
            body = gz
            encoding = "gzip"
        else:
            encoding = None
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if encoding:
            self.send_header("Content-Encoding", encoding)
        for key, value in SECURITY_HEADERS.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


class Reader(Base):
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self.reply(200, PAGE, "text/html; charset=utf-8", PAGE_GZ)
        elif path == "/graph.json":
            with lock:
                raw, gz = data["raw"], data["gz"]
            if raw is None:
                self.reply(503, b"no data yet\n")
            else:
                self.reply(200, raw, "application/json; charset=utf-8", gz)
        elif path == "/healthz":
            self.reply(200, b"ok\n")
        else:
            self.reply(404, b"not found\n")

    do_HEAD = do_GET


class Uploader(Base):
    def do_GET(self):
        if self.path == "/healthz":
            with lock:
                generated = data["generated"]
            self.reply(200, (generated or "no data yet").encode() + b"\n")
        elif self.path == "/fingerprint":
            with lock:
                mark = data["fingerprint"]
            self.reply(200, mark.encode() + b"\n")
        else:
            self.reply(404, b"not found\n")

    def do_PUT(self):
        if self.path != "/graph.json":
            self.reply(404, b"not found\n")
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            self.reply(411, b"Content-Length required\n")
            return
        if length <= 0 or length > MAX_BYTES:
            self.reply(413, b"too large\n")
            return
        raw = self.rfile.read(length)
        try:
            doc = json.loads(raw)
            notes = doc["notes"]
            if not isinstance(notes, list) or not all("path" in n and "title" in n for n in notes):
                raise ValueError("notes")
            generated = str(doc.get("generated", ""))
        except (ValueError, KeyError, TypeError):
            self.reply(400, b"not a graph document\n")
            return
        gz = gzip.compress(raw, 6)
        mark = self.headers.get("X-Fingerprint", "")
        mark = mark if re.fullmatch(r"[0-9a-f]{1,64}", mark) else ""
        with lock:
            data.update(raw=raw, gz=gz, generated=generated, fingerprint=mark)
        print("stored %d notes, %d bytes, generated %s" % (len(notes), len(raw), generated), flush=True)
        self.reply(204, b"")


def main():
    upload = ThreadingHTTPServer(("0.0.0.0", UPLOAD_PORT), Uploader)
    threading.Thread(target=upload.serve_forever, daemon=True).start()
    print("reading on :%d, upload on :%d" % (READ_PORT, UPLOAD_PORT), flush=True)
    ThreadingHTTPServer(("0.0.0.0", READ_PORT), Reader).serve_forever()


if __name__ == "__main__":
    main()
