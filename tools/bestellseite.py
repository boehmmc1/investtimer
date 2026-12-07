#!/usr/bin/env python3
"""Eigene Bestellseite /bestellen.html (Gesamtauftrag 02.12.2026, Block C) mit Stripe Payment Element.

Wird von build_v12.py nur mit IT_PAYWALL=1 erzeugt (Testumgebung). Ablauf auf einer Seite, ohne Scrollen (375x812, 390x844, Desktop):
  1. Ohne Sitzung: E-Mail -> 6-stelliger Code (Supabase OTP, Konto wird angelegt) -> weiter zu 2.
  2. Bestellung: gewaehltes Abo, "Heute 0,00 €, ab {Datum} ...", ein Satz zu Verlaengerung/Kuendigung, Partner-Code (optional),
     Zahlfeld (Stripe), Links, letzter Knopf "Zahlungspflichtig bestellen". Abbrechen jederzeit (Knopf + Schliessen) -> SetupIntent
     storniert, zurueck in den Premium-Dialog (/?premium=1).
  3. Bestaetigung: Abo, Testphase bis, erste Abbuchung am, Link zur Kuendigung.
Die Sitzung teilt sich die Seite mit der Hauptseite (localStorage investtimer-sitzung)."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import sys as _sys  # noqa: E402
_sys.path.insert(0, str(ROOT / "volafly-api"))
import investtimer_anbieter as anbieter  # noqa: E402

CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' https://js.stripe.com; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: https://*.stripe.com; font-src 'self'; frame-src https://js.stripe.com https://hooks.stripe.com; "
       "connect-src 'self' https://api.stripe.com https://owcmsgroqhawcjlehcjk.supabase.co; base-uri 'none'; form-action 'self'; object-src 'none'")

TEXTE = {
    "de": {
        "titel": "Bestellung", "schliessen": "Schließen", "abbrechen": "Abbrechen", "laedt": "Einen Moment …",
        "kontoTitel": "Zuerst dein Konto", "kontoText": "Gib deine E-Mail-Adresse ein. Wir schicken dir einen 6-stelligen Code, damit legst du dein Konto an.",
        "email": "E-Mail-Adresse", "codeSenden": "Code senden", "code": "Code aus der E-Mail", "codeText": "Wir haben dir einen Code an {email} geschickt.",
        "codeBestaetigen": "Bestätigen und weiter", "andereMail": "Andere E-Mail-Adresse",
        "monatlich": "InvestTimer Premium · Monatsabo", "jaehrlich": "InvestTimer Premium · Jahresabo",
        "heute": "Heute {heute}", "abMonat": "ab {datum} 4,99 € im Monat", "abJahr": "ab {datum} 39,99 € für das erste Jahr",
        "partner": "Partner-Code (optional)", "partnerOk": "Code gilt: {tage} Tage kostenlos.", "zahlung": "Zahlungsmittel",
        "bestellen": "Zahlungspflichtig bestellen", "agb": "Abo-Bedingungen", "widerruf": "Widerrufsbelehrung", "datenschutz": "Datenschutz",
        "ustInkl": "Preise inkl. USt.", "ustKlein": "Kein Ausweis der Umsatzsteuer nach § 19 UStG.",
        "fertigTitel": "Danke, dein Premium läuft.", "fertigAbo": "Abo", "fertigTest": "Testphase bis", "fertigErste": "Erste Abbuchung am",
        "fertigMail": "Die Bestätigung mit Vertrag, Abo-Bedingungen und Widerrufsbelehrung ist per E-Mail unterwegs.",
        "fertigKuendigen": "Kündigen geht jederzeit:", "kuendigenLink": "Verträge hier kündigen", "weiter": "Zu InvestTimer",
        "f_email": "Bitte gib eine gültige E-Mail-Adresse an.", "f_code": "Der Code stimmt nicht oder ist abgelaufen.", "f_codeKurz": "Der Code hat 6 Ziffern.",
        "f_rate": "Zu viele Versuche. Bitte warte kurz.", "f_schon_premium": "Du hast Premium bereits.", "f_zahlung": "Das Zahlungsmittel wurde nicht angenommen.",
        "f_code_unbekannt": "Diesen Code kennen wir nicht.", "f_code_abgelaufen": "Dieser Code ist abgelaufen.", "f_code_inaktiv": "Dieser Code ist nicht mehr aktiv.",
        "f_code_ausgeschoepft": "Dieser Code ist ausgeschöpft.", "f_code_schon_code": "Du hast schon einen anderen Code genutzt.",
        "f_kein_zahlfeld": "Das Zahlfeld ist gerade nicht verfügbar.", "f_allgemein": "Das hat nicht geklappt. Bitte versuche es noch einmal.",
        "testGenutzt": "Die kostenlose Testphase hast du schon genutzt.",
    },
    "en": {
        "titel": "Order", "schliessen": "Close", "abbrechen": "Cancel", "laedt": "One moment …",
        "kontoTitel": "First, your account", "kontoText": "Enter your email address. We will send you a 6-digit code to create your account.",
        "email": "Email address", "codeSenden": "Send code", "code": "Code from the email", "codeText": "We sent a code to {email}.",
        "codeBestaetigen": "Confirm and continue", "andereMail": "Use another email address",
        "monatlich": "InvestTimer Premium · Monthly", "jaehrlich": "InvestTimer Premium · Yearly",
        "heute": "Today {heute}", "abMonat": "from {datum} €4.99 per month", "abJahr": "from {datum} €39.99 for the first year",
        "partner": "Partner code (optional)", "partnerOk": "Code applied: {tage} days free.", "zahlung": "Payment method",
        "bestellen": "Order with obligation to pay", "agb": "Subscription terms", "widerruf": "Right of withdrawal", "datenschutz": "Privacy",
        "ustInkl": "Prices incl. VAT.", "ustKlein": "No VAT shown (small business, § 19 UStG).",
        "fertigTitel": "Thank you, your Premium is active.", "fertigAbo": "Plan", "fertigTest": "Trial until", "fertigErste": "First charge on",
        "fertigMail": "The confirmation with contract, terms and withdrawal notice is on its way by email.",
        "fertigKuendigen": "You can cancel at any time:", "kuendigenLink": "Cancel contracts here", "weiter": "Go to InvestTimer",
        "f_email": "Please enter a valid email address.", "f_code": "The code is wrong or has expired.", "f_codeKurz": "The code has 6 digits.",
        "f_rate": "Too many attempts. Please wait a moment.", "f_schon_premium": "You already have Premium.", "f_zahlung": "The payment method was declined.",
        "f_code_unbekannt": "We don't know this code.", "f_code_abgelaufen": "This code has expired.", "f_code_inaktiv": "This code is no longer active.",
        "f_code_ausgeschoepft": "This code has been used up.", "f_code_schon_code": "You already used a different code.",
        "f_kein_zahlfeld": "Payment is not available right now.", "f_allgemein": "That didn't work. Please try again.",
        "testGenutzt": "You have already used the free trial.",
    },
}

HTML = r"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta http-equiv="Content-Security-Policy" content="__CSP__">
<meta name="robots" content="noindex, nofollow">
<title>InvestTimer · Bestellung</title>
<link rel="icon" href="/icon-192.png">
<style>
:root{--bg:#f8f8f3;--text:#1c2f2b;--sub:#4f5f5a;--line:#d9ded8;--accent:#2e6d5c;--fehler:#b3261e}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--text);font:15px/1.4 -apple-system,"Segoe UI",Roboto,Arial,sans-serif}
main{max-width:460px;margin:0 auto;padding:calc(10px + env(safe-area-inset-top,0px)) 16px calc(12px + env(safe-area-inset-bottom,0px));width:100%;flex:1;display:flex;flex-direction:column;gap:8px}
body{display:flex;flex-direction:column;min-height:100dvh}
.kopf{display:flex;align-items:center;justify-content:space-between;min-height:40px}.kopf b{font-size:13px;letter-spacing:.6px;color:var(--sub)}
.zu{width:44px;height:44px;border:0;background:transparent;font-size:26px;color:var(--sub);cursor:pointer;border-radius:10px}
h1{font-size:20px;margin:0}p{margin:0}
.abo{border:1px solid var(--line);border-radius:12px;padding:10px 12px;background:#fff}
.abo b{display:block;font-size:15px}.abo .preis{font-size:15px;margin-top:2px}.abo .preis strong{font-size:17px}
.satz{font-size:12.5px;color:var(--sub)}
label{font-weight:600;font-size:13px;display:block;margin-bottom:3px}
input{font:inherit;font-size:16px;width:100%;min-height:44px;padding:8px 11px;border:1px solid #b8c4bd;border-radius:10px;background:#fff;color:var(--text)}
.code-zeile{display:flex;gap:10px;align-items:center}.code-zeile label{margin:0;flex:0 0 auto;max-width:48%}.code-zeile input{min-height:40px;padding:6px 10px;text-transform:uppercase;flex:1;min-width:0}
.kopf-r{display:flex;align-items:center;gap:2px}.leise.klein{width:auto;min-height:44px;padding:0 8px;font-size:14px}
.hinweis{font-size:12.5px;min-height:1.2em;margin-top:2px}.ok{color:var(--accent)}.fehler{color:var(--fehler)}
#zahlfeld{min-height:120px}
#schritt-bestellen{display:flex;flex-direction:column;gap:8px;flex:1}
.links{font-size:12px;color:var(--sub);display:flex;flex-wrap:wrap;gap:4px 10px}.links a{color:var(--sub)}
.knopf{min-height:50px;border:0;border-radius:10px;background:var(--accent);color:#fff;font-weight:700;font-size:16px;font-family:inherit;cursor:pointer;width:100%}
.knopf[disabled]{opacity:.6;cursor:default}
.leise{min-height:40px;border:0;background:transparent;color:var(--accent);font:inherit;font-weight:600;cursor:pointer;width:100%}
dl{display:grid;grid-template-columns:auto 1fr;gap:4px 14px;margin:8px 0}dt{color:var(--sub)}dd{margin:0}
.unten{margin-top:auto;display:grid;gap:4px}
[hidden]{display:none!important}
.test-band{position:sticky;top:0;z-index:9;background:#a24524;color:#fff;font:600 11px/1.4 system-ui,sans-serif;text-align:center;padding:4px 10px}
</style>
</head>
<body>
__BAND__
<main>
 <div class="kopf"><b>INVESTTIMER PREMIUM</b><span class="kopf-r"><button class="leise klein" type="button" id="abbrechen" data-t="abbrechen" hidden></button><button class="zu" type="button" id="zu" aria-label="Schließen">×</button></span></div>
 <section id="schritt-konto" hidden>
  <h1 data-t="kontoTitel"></h1><p class="satz" data-t="kontoText" style="margin:6px 0 10px"></p>
  <form id="form-mail" novalidate><label for="mail" data-t="email"></label><input id="mail" type="email" autocomplete="email" required maxlength="254">
   <p class="hinweis fehler" id="f-mail" role="alert"></p><button class="knopf" type="submit" data-t="codeSenden"></button></form>
  <form id="form-code" novalidate hidden><p class="satz" id="code-text" style="margin-bottom:8px"></p><label for="otp" data-t="code"></label>
   <input id="otp" inputmode="numeric" autocomplete="one-time-code" maxlength="6" pattern="[0-9]*">
   <p class="hinweis fehler" id="f-code" role="alert"></p><button class="knopf" type="submit" data-t="codeBestaetigen"></button>
   <button class="leise" type="button" id="andere-mail" data-t="andereMail"></button></form>
 </section>
 <section id="schritt-bestellen" hidden>
  <div class="abo"><b id="abo-name"></b><div class="preis"><strong id="heute"></strong>, <span id="ab"></span></div></div>
  <p class="satz" id="satz"></p>
  <div><div class="code-zeile"><label for="partner" data-t="partner"></label><input id="partner" autocomplete="off" maxlength="24" spellcheck="false" autocapitalize="characters"></div>
   <p class="hinweis" id="h-partner" role="status"></p></div>
  <div><label data-t="zahlung"></label><div id="zahlfeld"></div></div>
  <p class="links"><a href="/abo-bedingungen.html" target="_blank" rel="noopener" data-t="agb"></a><a href="/widerrufsbelehrung.html" target="_blank" rel="noopener" data-t="widerruf"></a><a href="/datenschutz.html" target="_blank" rel="noopener" data-t="datenschutz"></a><span id="ust"></span></p>
  <p class="links anbieter" id="anbieter">__ANBIETER__</p>
  <p class="hinweis fehler" id="f-bestellen" role="alert"></p>
  <div class="unten"><button class="knopf" type="button" id="bestellen" data-t="bestellen" disabled></button></div>
 </section>
 <section id="schritt-fertig" hidden tabindex="-1">
  <h1 data-t="fertigTitel"></h1>
  <dl><dt data-t="fertigAbo"></dt><dd id="f-abo"></dd><dt data-t="fertigTest" id="f-test-l"></dt><dd id="f-test"></dd><dt data-t="fertigErste"></dt><dd id="f-erste"></dd></dl>
  <p class="satz" data-t="fertigMail"></p>
  <p class="satz" style="margin-top:8px"><span data-t="fertigKuendigen"></span> <a href="/vertrag-kuendigen.html" data-t="kuendigenLink"></a></p>
  <div class="unten"><a class="knopf" href="/#konto" id="weiter" style="display:grid;place-items:center;text-decoration:none" data-t="weiter"></a></div>
 </section>
 <p id="laedt" class="satz" role="status" data-t="laedt"></p>
</main>
<script>
(()=>{
const T=__TEXTE__,AUTH=__AUTH__,SKEY='investtimer-sitzung';
const q=new URLSearchParams(location.search),sprache=(q.get('lang')||((()=>{try{return localStorage.getItem('investtimer-sprache')}catch{return null}})())||'de')==='en'?'en':'de';
const t=k=>T[sprache][k]||T.de[k]||k,$=s=>document.querySelector(s);
document.documentElement.lang=sprache;document.querySelectorAll('[data-t]').forEach(e=>e.textContent=t(e.dataset.t));$('#zu').setAttribute('aria-label',t('schliessen'));
let tarif=q.get('tarif')==='monatlich'?'monatlich':'jaehrlich',angebot=null,stripe=null,elements=null,fertig=false,codeOk=null,email='';
const datum=s=>new Date(s*1000).toLocaleDateString(sprache==='en'?'en-US':'de-DE',{day:'2-digit',month:'2-digit',year:'numeric'});
const euro=c=>sprache==='en'?'€'+(c/100).toFixed(2):(c/100).toFixed(2).replace('.',',')+' €';
const zeige=id=>{['#schritt-konto','#schritt-bestellen','#schritt-fertig','#laedt'].forEach(s=>$(s).hidden=s!==id);$('#abbrechen').hidden=id!=='#schritt-bestellen'};
const merke=s=>{try{s?localStorage.setItem(SKEY,JSON.stringify(s)):localStorage.removeItem(SKEY)}catch{}};
const gemerkt=()=>{try{return JSON.parse(localStorage.getItem(SKEY)||'null')}catch{return null}};
const sb=(p,o={})=>fetch(AUTH.url+p,{...o,headers:{apikey:AUTH.key,'Content-Type':'application/json',...(o.headers||{})}});
async function token(){let s=gemerkt();if(!s||!s.access_token)return null;
 if(Date.now()/1000>(s.expires_at||0)-60){const r=await sb('/auth/v1/token?grant_type=refresh_token',{method:'POST',body:JSON.stringify({refresh_token:s.refresh_token})});
  if(!r.ok){merke(null);return null}const d=await r.json();s={access_token:d.access_token,refresh_token:d.refresh_token,expires_at:Math.floor(Date.now()/1000)+(d.expires_in||3600)};merke(s)}
 return s.access_token}
async function api(p,body){const tok=await token();if(!tok)throw 'login';const r=await fetch('/api/'+p,{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json',Authorization:'Bearer '+tok},body:JSON.stringify(body||{})});
 const d=await r.json().catch(()=>({}));if(!r.ok)throw Object.assign(new Error(d.error||r.status),{code:d.error||r.status,grund:d.grund});return d}
function zurueck(){location.href='/?premium=1&tarif='+tarif+(sprache==='en'?'&lang=en':'')}
async function abbrechen(){if(fertig){location.href='/#konto';return}
 const b=$('#abbrechen');b.disabled=true;try{if(angebot)await api('abo/bestellung/abbrechen',{setupIntent:angebot.setupIntent})}catch{}zurueck()}
$('#zu').onclick=abbrechen;$('#abbrechen').onclick=abbrechen;
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!fertig)abbrechen()});
/* 1. Konto: E-Mail und Code (Supabase OTP; neues Konto wird angelegt) */
$('#form-mail').addEventListener('submit',async e=>{e.preventDefault();const f=$('#f-mail'),k=e.target.querySelector('button');f.textContent='';
 email=$('#mail').value.trim().toLowerCase();if(!/^[^@\s]+@[^@\s]+\.[a-z]{2,}$/i.test(email)){f.textContent=t('f_email');return}
 k.disabled=true;try{const r=await sb('/auth/v1/otp',{method:'POST',body:JSON.stringify({email,create_user:true})});if(!r.ok)throw r.status;
  $('#form-mail').hidden=true;$('#form-code').hidden=false;$('#code-text').textContent=t('codeText').replace('{email}',email);$('#otp').focus()}
 catch(x){f.textContent=t(x===429?'f_rate':'f_allgemein')}k.disabled=false});
$('#andere-mail').onclick=()=>{$('#form-code').hidden=true;$('#form-mail').hidden=false;$('#mail').focus()};
$('#form-code').addEventListener('submit',async e=>{e.preventDefault();const f=$('#f-code'),k=e.target.querySelector('button'),c=$('#otp').value.trim();f.textContent='';
 if(!/^\d{6}$/.test(c)){f.textContent=t('f_codeKurz');return}k.disabled=true;
 try{let r=await sb('/auth/v1/verify',{method:'POST',body:JSON.stringify({type:'email',email,token:c})});
  if(!r.ok)r=await sb('/auth/v1/verify',{method:'POST',body:JSON.stringify({type:'signup',email,token:c})});
  if(!r.ok)throw r.status;const d=await r.json();merke({access_token:d.access_token,refresh_token:d.refresh_token,expires_at:Math.floor(Date.now()/1000)+(d.expires_in||3600)});
  await bestellung()}catch(x){f.textContent=t(x===429?'f_rate':'f_code');k.disabled=false}});
/* 2. Bestellung */
function angebotZeigen(){const a=angebot;$('#abo-name').textContent=t(tarif);
 $('#heute').textContent=t('heute').replace('{heute}',euro(a.heuteCent));$('#ab').textContent=t(tarif==='monatlich'?'abMonat':'abJahr').replace('{datum}',datum(a.ersteAbbuchung));
 $('#satz').textContent=(sprache==='en'?a.satzEn:a.satz)+(a.testErlaubt?'':' '+t('testGenutzt'));$('#ust').textContent=t(a.kleinunternehmer?'ustKlein':'ustInkl')}
async function bestellung(){zeige('#laedt');
 try{angebot=await api('abo/bestellung',{tarif,code:q.get('code')||''});angebot._basis=angebot.ersteAbbuchung-(angebot.testTage||0)*86400;email=email||angebot.email||''}
 catch(x){if(x==='login'){zeige('#schritt-konto');$('#mail').focus();return}
  if(x.code==='schon_premium'){location.href='/#konto';return}
  zeige('#schritt-bestellen');$('#f-bestellen').textContent=t('f_'+x.code)!=='f_'+x.code?t('f_'+x.code):t('f_allgemein');return}
 if(q.get('code')){$('#partner').value=q.get('code');codePruefen()}
 angebotZeigen();zeige('#schritt-bestellen');
 if(!angebot.pk){$('#f-bestellen').textContent=t('f_kein_zahlfeld');return}
 const s=document.createElement('script');s.src='https://js.stripe.com/v3/';s.onload=()=>{
  stripe=Stripe(angebot.pk,{locale:sprache});elements=stripe.elements({clientSecret:angebot.clientSecret,appearance:{theme:'stripe',variables:{colorPrimary:'#2e6d5c',borderRadius:'10px',fontSizeBase:'15px',spacingUnit:'2px'}}});
  const pe=elements.create('payment',{layout:'tabs',fields:{billingDetails:{email:'never'}},wallets:{applePay:'never',googlePay:'never',link:'never'}});pe.mount('#zahlfeld');
  pe.on('ready',()=>{$('#bestellen').disabled=false})};
 s.onerror=()=>{$('#f-bestellen').textContent=t('f_kein_zahlfeld')};document.head.append(s)}
let codeLauf=0;
async function codePruefen(){const c=$('#partner').value.trim(),h=$('#h-partner'),n=++codeLauf;h.textContent='';h.className='hinweis';codeOk=null;
 if(!c){if(angebot&&angebot.testErlaubt){angebot.testTage=30;neuRechnen()}return}
 try{const d=await api('abo/code',{code:c});if(n!==codeLauf)return;
  if(d.gueltig){codeOk=c;h.textContent=t('partnerOk').replace('{tage}',d.testTage);h.className='hinweis ok';if(angebot&&angebot.testErlaubt){angebot.testTage=d.testTage;neuRechnen()}}
  else{h.textContent=t('f_code_'+d.grund);h.className='hinweis fehler';if(angebot&&angebot.testErlaubt){angebot.testTage=30;neuRechnen()}}}catch{}}
function neuRechnen(){/* Datum der ersten Abbuchung bei 30 bzw. 60 Tagen (Server rechnet beim Abschluss verbindlich) */
 angebot.ersteAbbuchung=angebot._basis+angebot.testTage*86400;
 const d=datum(angebot.ersteAbbuchung),m=tarif==='monatlich';
 angebot.satz=angebot.testTage?('Die ersten '+angebot.testTage+' Tage sind kostenlos. Danach '+(m?'4,99 € im Monat, erste Abbuchung am '+d+'. Das Abo verlängert sich monatlich, bis du kündigst. Kündigen geht jederzeit, auch in der Testphase.':'39,99 € für das erste Jahr, erste Abbuchung am '+d+'. Danach läuft das Abo unbefristet weiter und ist jederzeit mit einem Monat Frist kündbar; zu viel Gezahltes erstatten wir anteilig.')):angebot.satz;
 angebot.satzEn=angebot.testTage?('The first '+angebot.testTage+' days are free. Then '+(m?'€4.99 per month, first charge on '+d+'. The subscription renews monthly until you cancel. You can cancel at any time, including during the trial.':'€39.99 for the first year, first charge on '+d+'. After that the subscription continues indefinitely and can be cancelled at any time with one month\'s notice; we refund any overpayment pro rata.')):angebot.satzEn;
 angebotZeigen()}
$('#partner').addEventListener('change',codePruefen);$('#partner').addEventListener('blur',codePruefen);
$('#bestellen').onclick=async()=>{const b=$('#bestellen'),f=$('#f-bestellen');f.textContent='';b.disabled=true;$('#abbrechen').disabled=true;
 try{const {error}=await stripe.confirmSetup({elements,redirect:'if_required',confirmParams:{return_url:location.href,payment_method_data:{billing_details:{email:email||angebot.email}}}});
  if(error)throw {code:'zahlung',msg:error.message};
  let d=await api('abo/bestellung/abschliessen',{setupIntent:angebot.setupIntent,code:codeOk||''});
  if(d.aktion){const r=await stripe.handleNextAction({clientSecret:d.aktion});if(r.error)throw {code:'zahlung',msg:r.error.message};d=await api('abo/bestellung/abschliessen',{setupIntent:angebot.setupIntent,code:codeOk||''})}
  fertigZeigen(d)}
 catch(x){if(!x||!x.code)console.error('Bestellung:',x);f.textContent=x.msg||(t('f_'+x.code)!=='f_'+x.code?t('f_'+x.code):t('f_allgemein'));b.disabled=false;$('#abbrechen').disabled=false}};
function fertigZeigen(d){fertig=true;$('#f-abo').textContent=t(d.tarif||tarif)+' · '+euro(d.betragCent)+(sprache==='en'?(d.tarif==='monatlich'?' / month':' / year'):(d.tarif==='monatlich'?' / Monat':' / Jahr'));
 $('#f-test').textContent=d.testBis?datum(d.testBis):'—';$('#f-test-l').hidden=$('#f-test').hidden=!d.testBis;$('#f-erste').textContent=d.ersteAbbuchung?datum(d.ersteAbbuchung):'—';
 zeige('#schritt-fertig');$('#schritt-fertig').focus();history.replaceState(null,'','/bestellen.html?fertig=1')}
(async()=>{if(await token())bestellung();else{zeige('#schritt-konto');$('#mail').focus()}})();
})();
</script>
</body>
</html>
"""


def bauen(ziel, anmeldung, testumgebung=False):
    _anb = anbieter.daten()   # Anbieterangaben aus deploy/anbieter.json (E-35)
    band = ('<div class="test-band" role="note">TESTUMGEBUNG – keine echten Zahlungen</div>' if testumgebung else "")
    html = (HTML.replace("__CSP__", CSP).replace("__BAND__", band)
            .replace("__ANBIETER__", __import__("html").escape("Anbieter: %s, %s · %s" % (_anb["name"], anbieter.anschrift(_anb), _anb["email"])))
            .replace("__TEXTE__", json.dumps(TEXTE, ensure_ascii=False))
            .replace("__AUTH__", json.dumps({"url": anmeldung["url"], "key": anmeldung["anonKey"]})))
    import build_v12
    build_v12.skripte_pruefen(html, "bestellen.html")
    (Path(ziel) / "bestellen.html").write_text(html, encoding="utf-8")
    return Path(ziel) / "bestellen.html"


if __name__ == "__main__":
    import sys
    a = json.loads((ROOT / "deploy" / "supabase.json").read_text())
    print(bauen(sys.argv[1] if len(sys.argv) > 1 else ROOT / "public", a, os.environ.get("IT_TESTUMGEBUNG") == "1"))
