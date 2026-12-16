#!/usr/bin/env python3
"""Kent İçi Rota Planlayıcı için küçük web arayüzü.

C programına dokunmaz: her istekte ./bin/rota'yı çalıştırıp menü
girdilerini stdin'den verir ve çıktısını okur. Yol kapatma, undo/redo ve
yoğunluk gibi durum değiştiren işlemler sunucuda bir listede tutulur ve her
istekte baştan yeniden oynatılır (program her seferinde aynı duruma gelir).

Kullanım:  make && python3 web/server.py   →  http://localhost:8000
"""
import csv
import json
import os
import re
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin", "rota")
DATA = os.path.join(ROOT, "data")
PORT = int(os.environ.get("PORT", "8000"))

history = []   # durum değiştiren komutlar: her biri menü girdisi satırları listesi
STATEFUL = {"5", "6", "8", "9", "10"}


def read_csv(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run(cmds):
    """Komutları sırayla menüye verir; her komutun çıktısını ve son menüdeki
    undo/redo stack boyutlarını döndürür."""
    script = "".join(line + "\n" for cmd in cmds for line in cmd) + "0\n"
    out = subprocess.run([BIN, "-d", DATA], input=script, capture_output=True,
                         text=True, timeout=10, cwd=ROOT).stdout
    parts = out.split("\n=== Kent Ici")
    outputs = []
    for p in parts[1:-1]:
        body = p.split("Secim: ", 1)[1] if "Secim: " in p else p
        # aynı satıra yazılan istemleri temizle
        body = re.sub(r"(Nereden|Nereye ?|Durak|1\. istasyon|2\. istasyon|Secim|Yeni deger \(1-5\)"
                      r"|Durak adi veya basi \(or\. 'koz', 'kadikoy'\)): ", "", body)
        body = re.sub(r"Hat \([^)]*\): ", "", body)
        body = re.sub(r"(Yogunluk|Tercih):\n(  \d\) .*\n)+", "", body)   # alt menü metni
        outputs.append(body.strip("\n"))
    m = re.search(r"undo\)\s+\[(\d+)\].*?redo\)\s+\[(\d+)\]", parts[-1], re.S)
    stacks = {"undo": int(m.group(1)), "redo": int(m.group(2))} if m else {}
    return outputs, stacks


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            with open(os.path.join(ROOT, "web", "index.html"), "rb") as f:
                self.send(200, f.read(), "text/html; charset=utf-8")
        elif self.path == "/api/data":
            self.send(200, json.dumps({
                "stops": read_csv("stops.csv"), "lines": read_csv("lines.csv"),
                "edges": read_csv("edges.csv"), "transfers": read_csv("transfers.csv"),
            }, ensure_ascii=False))
        else:
            self.send(404, '{"error":"yok"}')

    def do_POST(self):
        global history
        n = int(self.headers.get("Content-Length", "0"))
        req = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/api/reset":
            history = []
            cmd = None
        elif self.path == "/api/run":
            cmd = [str(x) for x in req.get("input", [])]
            if not cmd:
                return self.send(400, '{"error":"bos girdi"}')
        else:
            return self.send(404, '{"error":"yok"}')

        cmds = history + ([cmd] if cmd else []) + [["7"]]   # sonda kapalı yolları da al
        try:
            outputs, stacks = run(cmds)
        except Exception as e:   # noqa: BLE001
            return self.send(500, json.dumps({"error": str(e)}))
        stateful = cmd and cmd[0] in STATEFUL and not (cmd[0] == "10" and cmd[1:2] == ["1"])
        if stateful:
            history.append(cmd)
        closed = [] if "yok" in outputs[-1] else [
            l.strip() for l in outputs[-1].splitlines() if l.strip()]
        self.send(200, json.dumps({
            "output": outputs[-2] if cmd else "Sifirlandi.",
            "closed": closed, "stacks": stacks,
        }, ensure_ascii=False))

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    if not os.path.exists(BIN):
        sys.exit("Once 'make' ile programi derleyin (bin/rota bulunamadi).")
    print(f"Web arayuzu: http://localhost:{PORT}  (durdurmak icin Ctrl+C)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
