"""kicad-plus bom export --check-urls の確かめ方の試験（ネットにはつながない。この中に小さな HTTP の口を立てる）
   使い方: python3 url_check_test.py <tools のフォルダ>  → ok"""
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, sys.argv[1])
import kbomx  # noqa: E402


class H(BaseHTTPRequestHandler):
    def do_HEAD(self):
        if self.path == "/nohead":   # HEAD を受けない店（GET なら開ける）
            self.send_response(405)
        else:
            self.send_response(200 if self.path == "/ok" or self.path == "/nohead" else 404)
        self.end_headers()

    def do_GET(self):
        self.send_response(200 if self.path in ("/ok", "/nohead") else 404)
        self.end_headers()
        self.wfile.write(b"x")

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"
r = {p: kbomx.check_url(base + p, timeout=5) for p in ("/ok", "/nohead", "/gone")}
srv.shutdown()
assert r["/ok"]["ok"] and r["/ok"]["status"] == 200, r
assert r["/nohead"]["ok"], r
assert not r["/gone"]["ok"] and r["/gone"]["status"] == 404, r
assert not kbomx.check_url("ftp://example.invalid/x")["ok"]
print("ok")
