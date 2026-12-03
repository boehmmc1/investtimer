#!/usr/bin/env python3
"""Nachgebaute Dienste fuer den Lasttest der Testumgebung (Folgeauftrag 03.12.2026, 3d): KI ohne echte API, Mailversand simuliert.
  POST /v1/messages  -> feste Testantwort im Anthropic-Format nach 1,5-3 s (wie ein echtes Modell), usage fuer die Kostenbuchung
  POST /emails       -> {"id": ...} mit Free-Kontingent-Headern (zaehlt nur, versendet nichts)
Zaehler in <ausgabe>/dienste.json (alle 5 s). Aufruf: testumgebung_dienste.py <port> <ausgabe-ordner>"""
import json
import random
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT, AUS = int(sys.argv[1]), Path(sys.argv[2])
Z = {"ki": 0, "mails": 0, "betreffe": {}}
SPERRE = threading.Lock()


class Dienste(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _json(self, d, status=200, kopf=None):
        b = json.dumps(d).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        for k, v in (kopf or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if self.path.startswith("/v1/messages"):
            with SPERRE:
                Z["ki"] += 1
            time.sleep(random.uniform(1.5, 3.0))
            return self._json({"id": "msg_last", "type": "message", "role": "assistant", "model": d.get("model"),
                               "content": [{"type": "text", "text": "Testantwort (Lasttest): Der Marktstress liegt im mittleren Bereich. "
                                            "Die Schwankungen sind leicht erhöht, die Stimmung ist gedämpft."}],
                               "stop_reason": "end_turn", "stop_sequence": None,
                               "usage": {"input_tokens": 1200, "output_tokens": 60, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}})
        if self.path.startswith("/emails") or "/resend" in self.path:
            with SPERRE:
                Z["mails"] += 1
                b = (d.get("subject") or "?")[:40]
                Z["betreffe"][b] = Z["betreffe"].get(b, 0) + 1
            return self._json({"id": "sim-%d" % Z["mails"]}, kopf={"x-resend-daily-quota": "0", "x-resend-monthly-quota": "0"})
        self._json({}, 404)

    def do_GET(self):
        self._json({"ok": True})


def schreiben():
    while True:
        (AUS / "dienste.json").write_text(json.dumps(Z))
        time.sleep(5)


AUS.mkdir(parents=True, exist_ok=True)
threading.Thread(target=schreiben, daemon=True).start()
ThreadingHTTPServer(("127.0.0.1", PORT), Dienste).serve_forever()
