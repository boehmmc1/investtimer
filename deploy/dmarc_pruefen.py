#!/usr/bin/env python3
"""Taeglich (F4, 07.12.2026): ist der DMARC-Eintrag _dmarc.investtimer.net gesetzt? SPF und DKIM fuer Resend werden mitgeprueft.
Meldet per Mail an info@ nur, wenn sich der Stand aendert (erstmals gesetzt, wieder weg, Wert geaendert); sonst nur eine Zeile ins Journal.
Stand: /var/lib/investtimer/dmarc.json"""
import json
import subprocess
import sys
import time
from pathlib import Path

STAND = Path("/var/lib/investtimer/dmarc.json")


def txt(name):
    r = subprocess.run(["dig", "+short", "TXT", name, "@1.1.1.1"], capture_output=True, text=True, timeout=20)
    return [z.strip().strip('"').replace('" "', "") for z in r.stdout.splitlines() if z.strip()]


dmarc = [z for z in txt("_dmarc.investtimer.net") if z.lower().startswith("v=dmarc1")]
spf_send = any("include:amazonses.com" in z for z in txt("send.investtimer.net"))
dkim = any(z.startswith("p=") for z in txt("resend._domainkey.investtimer.net"))
jetzt = {"dmarc": dmarc[0] if dmarc else None, "spf_resend": spf_send, "dkim_resend": dkim}
alt = json.loads(STAND.read_text()) if STAND.exists() else {}
print("DMARC %s · SPF Resend %s · DKIM Resend %s" % (jetzt["dmarc"] or "fehlt", "ok" if spf_send else "FEHLT", "ok" if dkim else "FEHLT"))
STAND.write_text(json.dumps(dict(jetzt, geprueft=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()))))
if {k: alt.get(k) for k in jetzt} != jetzt and alt and "--still" not in sys.argv:
    sys.path.insert(0, "/root/volafly-chat")
    import investtimer_mailversand as mv
    if jetzt["dmarc"]:
        betreff = "InvestTimer Betrieb: DMARC-Eintrag ist gesetzt"
    else:
        betreff = "InvestTimer Betrieb: DMARC/SPF/DKIM geaendert – bitte pruefen"
    mv.resend_post({"from": mv.ABSENDER_BETRIEB, "to": [mv.AN_MICHEL], "subject": betreff,
                    "text": "Taegliche DNS-Pruefung investtimer.net:\n\nDMARC: %s\nSPF fuer Resend (send.investtimer.net): %s\nDKIM fuer Resend: %s\n\nvorher: %s"
                    % (jetzt["dmarc"] or "fehlt", "ok" if spf_send else "fehlt", "ok" if dkim else "fehlt", json.dumps(alt, ensure_ascii=False))}, "betrieb")
