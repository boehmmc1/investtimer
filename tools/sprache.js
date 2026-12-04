/* Gewaehlte Sprache merken (Befund Michel 04.12.2026, P3): angemeldet im Konto (Supabase user_metadata.sprache), sonst im Browser.
   Beim Laden: ?lang= aus einem geteilten Link hat Vorrang (teilen.js), sonst Browser-Speicher sofort, angemeldet danach der Kontostand. */
(()=>{
const KEY='investtimer-sprache',ok=s=>s==='de'||s==='en';
let still=false;  /* eigene Umschaltung beim Laden nicht wieder speichern */
function setzen(sp){if(!ok(sp)||document.documentElement.lang===sp)return;const h=$('#header-language');if(!h)return;
 still=true;h.value=sp;h.dispatchEvent(new Event('change',{bubbles:true}));still=false}
function browser(sp){try{if(sp)localStorage.setItem(KEY,sp);return localStorage.getItem(KEY)}catch{return null}}
async function konto(sp){  /* ohne sp: lesen; mit sp: speichern. Fehler still (Sprache bleibt dann im Browser gemerkt) */
 try{const tok=IT.session&&await IT.token();if(!tok)return null;
  const r=await fetch(IT.authUrl+'/auth/v1/user',{method:sp?'PUT':'GET',headers:{apikey:IT.authKey,Authorization:'Bearer '+tok,'Content-Type':'application/json'},
   body:sp?JSON.stringify({data:{sprache:sp}}):undefined});
  return r.ok?((await r.json()).user_metadata||{}).sprache||null:null}catch{return null}}
document.addEventListener('change',e=>{if(still||e.target.id!=='header-language'||!ok(e.target.value))return;browser(e.target.value);konto(e.target.value)});
IT.spracheGemerkt=()=>browser();
const link=new URLSearchParams(location.search).get('lang');
if(!ok(link)){setzen(browser());
 /* angemeldet: Kontostand gilt (anderes Geraet), sobald die Sitzung steht */
 let geprueft=false;const ausKonto=async()=>{if(geprueft||!IT.session)return;geprueft=true;const sp=await konto();if(ok(sp)){browser(sp);setzen(sp)}};
 document.addEventListener('investtimer:update',ausKonto);ausKonto()}
})();
