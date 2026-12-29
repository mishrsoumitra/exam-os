"""Serves the test page and guest checks, and records what the guest reports."""
import http.server
import pathlib
import socket
import sys
import threading
import time
import urllib.parse

here = pathlib.Path(__file__).parent
work = pathlib.Path(sys.argv[1])
start = time.time()
# This computer's own address: open to the guest, but not in its exam.conf.
probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
probe.connect(("192.0.2.1", 9))
FILES = ("index.html", "guest-checks.sh", "hardware-checks.sh")
OWN_ADDRESS = probe.getsockname()[0]


class Handler(http.server.BaseHTTPRequestHandler):
    def log(self, text):
        with open(work / "server.log", "a", encoding="utf-8") as handle:
            handle.write(f"{time.time() - start:7.1f}s {text}\n")

    log_message = lambda *_: None  # noqa: E731

    def do_GET(self):
        self.log(urllib.parse.unquote(self.path))
        name = self.path.partition("?")[0].strip("/") or "index.html"
        name = name if name in FILES else None
        body = (here / name).read_bytes() if name else b"ok"
        body = body.replace(b"@OWN_ADDRESS@", OWN_ADDRESS.encode())
        self.send_response(200)
        self.send_header("Content-Type", "text/html" if name == "index.html" else "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        received = time.time()
        data = self.rfile.read(int(self.headers["Content-Length"]))
        name = self.path.strip("/").replace("/", "_")
        (work / name).write_bytes(data)
        (work / f"{name}.received").write_text(str(received))
        self.log(f"saved {self.path}")
        self.send_response(200)
        self.end_headers()


def answer_dns(port):
    """Answers every name with this computer's own address."""
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("0.0.0.0", port))
    while True:
        query, client = server.recvfrom(1500)
        end = query.index(0, 12) + 5
        is_a = query[end - 4:end - 2] == b"\0\1"
        reply = query[:2] + b"\x81\x80\0\1" + (b"\0\1" if is_a else b"\0\0") + bytes(4) + query[12:end]
        if is_a:
            reply += b"\xc0\x0c\0\1\0\1\0\0\0\x3c\0\4" + socket.inet_aton(OWN_ADDRESS)
        server.sendto(reply, client)


threading.Thread(target=answer_dns, args=(10000,), daemon=True).start()
# A second, open port that the exam user must not be able to reach.
threading.Thread(target=http.server.ThreadingHTTPServer(("0.0.0.0", 9000), Handler).serve_forever,
                 daemon=True).start()
http.server.ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
