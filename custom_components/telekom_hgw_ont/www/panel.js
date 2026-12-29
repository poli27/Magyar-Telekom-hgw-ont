/* Local Home Assistant custom panel. No external scripts, tracking, credentials
 * or modem requests. HA authenticates the read-only snapshot and native services. */
const TAG = "telekom-hgw-ont-panel";
const INTEGRATION = "/config/integrations/integration/telekom_hgw_ont";
const CSS = `
:host{display:block;color:var(--primary-text-color,#202124);background:var(--primary-background-color,#f3f5f7);height:100%;font-family:var(--paper-font-body1_-_font-family,Roboto,Arial,sans-serif);--panel-bg:var(--card-background-color,#fff);--line:var(--divider-color,#d7dce0);--sub:var(--secondary-text-color,#667085);--accent:var(--primary-color,#03a9f4);--good:#169a69;--warn:#cf9414;--bad:#d64646}
*{box-sizing:border-box}main{max-width:1450px;margin:0 auto;padding:20px 24px 48px;display:grid;gap:16px}
.header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
h1,h2,h3,p{margin:0}h1{font-size:clamp(22px,3vw,30px);font-weight:750;letter-spacing:-.03em}h2{font-size:19px;font-weight:650}h3{font-size:14px;font-weight:650}
.muted{color:var(--sub);font-size:13px;line-height:1.55}.eyebrow{font-size:11px;letter-spacing:.11em;text-transform:uppercase;color:var(--sub);font-weight:700}
.heading{display:flex;gap:8px;align-items:center}.toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
button,.button,select{font:inherit;border:1px solid var(--line);border-radius:8px;padding:8px 12px;color:var(--primary-text-color,#202124);background:var(--panel-bg);text-decoration:none;cursor:pointer}
button:hover,.button:hover{border-color:var(--accent);color:var(--accent)}button:focus-visible,.button:focus-visible,select:focus-visible,summary:focus-visible{outline:2px solid var(--accent);outline-offset:3px}button:disabled,select:disabled{opacity:.5;cursor:not-allowed}
.primary{color:var(--text-primary-color,#fff);background:var(--accent);border-color:var(--accent)}.primary:hover{color:var(--text-primary-color,#fff);filter:brightness(.93)}
.hero,.card,details{background:var(--panel-bg);border-radius:14px;border:1px solid var(--line);box-shadow:0 2px 6px #0000000a}.hero{padding:18px 20px;display:grid;gap:10px}
.hero-head{display:flex;justify-content:space-between;align-items:start;gap:12px;flex-wrap:wrap}.hero h2{font-size:clamp(20px,3vw,26px)}
.status{font-size:13px;font-weight:650;display:inline-flex;align-items:center;gap:7px;line-height:1.4;padding:5px 9px;border-radius:20px;border:1px solid currentColor}.status::before{content:"";width:9px;height:9px;background:currentColor;border-radius:50%}
.good{color:var(--good)}.warn{color:var(--warn)}.bad{color:var(--bad)}.neutral{color:var(--sub)}
.tabs{display:flex;align-items:center;gap:6px;overflow-x:auto;padding:2px 0}.tabs button{white-space:nowrap;flex-shrink:0}.tabs .selected{color:var(--accent);border-color:var(--accent);font-weight:700}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px}.kpi{padding:12px;border:1px solid var(--line);border-radius:10px;display:grid;gap:5px;min-width:0}.kpi strong{font-weight:650;font-size:19px;overflow-wrap:anywhere;line-height:1.2}.kpi span{font-size:12px;color:var(--sub);line-height:1.45}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;align-items:start}.card{padding:15px;min-width:0}.card-head{margin-bottom:10px;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.rows{display:grid;gap:0}.row{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:10px;align-items:center;padding:9px 0;border-bottom:1px solid var(--line);min-height:37px}.row:last-child{border:0}.row .label{font-size:13px;color:var(--sub);overflow-wrap:anywhere}.row .value{font-size:14px;font-weight:550;overflow-wrap:anywhere}
.row button{justify-self:start;max-width:100%;text-align:left}.row select{width:100%;min-width:0}.row .unit{color:var(--sub);font-weight:400;font-size:12px;margin-left:4px}
.details-wrap{display:grid;gap:8px}.details-wrap details{overflow:hidden}.details-wrap summary{padding:13px 15px;display:flex;align-items:center;justify-content:space-between;font-size:15px;font-weight:650;cursor:pointer;list-style:none}.details-wrap summary::-webkit-details-marker{display:none}.details-wrap summary::after{content:"▾";font-size:16px;color:var(--sub)}.details-wrap details:not([open]) summary::after{content:"▸"}.details-wrap .body{padding:0 15px 14px}
.table-scroll{overflow:auto;max-height:520px;overscroll-behavior:contain;border:1px solid var(--line);border-radius:10px}table{border-collapse:collapse;width:100%;font-size:12.5px;white-space:nowrap;min-width:580px}th,td{text-align:left;padding:9px 10px;border-bottom:1px solid var(--line)}th{position:sticky;top:0;background:var(--panel-bg);z-index:1;font-size:12px;color:var(--sub);font-weight:650}tbody tr:last-child td{border-bottom:0}td.num{font-variant-numeric:tabular-nums}td .metric{display:inline-flex;align-items:center;gap:5px;font-weight:700}td .metric::before{content:"";width:8px;height:8px;background:currentColor;border-radius:50%;display:inline-block}td .metric.neutral::before{display:none}
.legend{display:flex;flex-wrap:wrap;gap:8px;font-size:12px;margin:9px 0 0}.legend span{font-weight:650}
.events{display:grid;gap:6px;max-height:260px;overflow-y:auto}.line{padding:8px;background:var(--primary-background-color,#f3f5f7);border-radius:6px;font-size:12px;font-family:ui-monospace,SFMono-Regular,Consolas,monospace;overflow-wrap:anywhere}
.notice{padding:10px 12px;border-left:3px solid var(--warn);border-radius:6px;background:color-mix(in srgb,var(--warn) 9%,transparent);font-size:13px;line-height:1.45}.error{border-left-color:var(--bad)}.empty{text-align:center;padding:32px 12px;color:var(--sub)}
.action-message{color:var(--sub);font-size:13px;line-height:1.5}.footer{font-size:12px;color:var(--sub);padding-top:5px}.toggle{display:inline-flex;gap:8px;align-items:center}.toggle.on{border-color:var(--good);color:var(--good)}.toggle .dot{width:10px;height:10px;background:currentColor;border-radius:50%}
@media(max-width:720px){main{padding:14px 12px 40px;gap:12px}.grid{grid-template-columns:1fr;gap:12px}.hero{padding:15px}.card{padding:12px}.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.kpi{padding:10px}.kpi strong{font-size:16px}.row{grid-template-columns:minmax(0,1.2fr) minmax(0,1fr)}.toolbar{width:100%;gap:6px}.toolbar .button,.toolbar button{font-size:12px;padding:8px 10px}.table-scroll{max-height:420px}}
`;
const LABELS={overview:"Áttekintés",controls:"Vezérlők",docsis:"DOCSIS kapcsolat",optical:"Optikai kapcsolat",wifi:"Wi-Fi és vendéghálózat",network:"Hálózat / WAN és LAN",interfaces:"Ethernet és interfészek",traffic:"Forgalmi adatok",events:"Események",details:"További eszközadatok"};
const PRIORITY=["cable_link","docsis_status","status","internet_status","network_access","pon_status","gpon_state","uptime","online_since","last_successful_poll","last_success","ds_locked","us_locked","downstream_channels","upstream_channels","snr_min","ds_power_min","us_power_max","rx_power","tx_power","temperature","voltage","memory_usage","memory_used","uncorrectable_total"];
const DOCSIS_TITLES={ds30:"DS 3.0 · Letöltési csatornák (SC-QAM)",ds31:"DS 3.1 · Letöltési csatornák (OFDM)",us30:"US 3.0 · Feltöltési csatornák",us31:"US 3.1 · Feltöltési csatornák (OFDMA)"};
const el=(tag,cls,text)=>{const x=document.createElement(tag);if(cls)x.className=cls;if(text!==undefined&&text!==null)x.textContent=String(text);return x};
const missing=v=>v===undefined||v===null||v===""||v==="unknown"||v==="unavailable";
const fmt=(v,unit)=>{
 if(missing(v))return "–";
 if(typeof v==="boolean")return v?"Igen":"Nem";
 if(unit==="s"&&Number.isFinite(Number(v))){let sec=Math.max(0,Math.floor(Number(v)));const d=Math.floor(sec/86400),h=Math.floor(sec%86400/3600),m=Math.floor(sec%3600/60);return d+" nap "+h+" óra "+m+" perc";}
 if(unit==="B"&&Number.isFinite(Number(v))){let n=Number(v),i=0;const units=["B","kB","MB","GB","TB"];while(n>=1000&&i<4){n/=1000;i++}return n.toLocaleString("hu-HU",{maximumFractionDigits:2})+" "+units[i]}
 if(typeof v==="number")return v.toLocaleString("hu-HU",{maximumFractionDigits:3})+(unit?" "+unit:"");
 if(typeof v==="string"&&/^\d{4}-\d{2}-\d{2}T/.test(v)&&Number.isFinite(Date.parse(v)))return new Date(v).toLocaleString("hu-HU");
 return String(v)+(unit?" "+unit:"");
};
function signalClass(value,type){
 if(typeof value!=="number"||!Number.isFinite(value))return "neutral";
 if(type==="snr")return value>=36?"good":"bad";
 if(type==="ds")return Math.abs(value)<=8?"good":Math.abs(value)<=12?"warn":"bad";
 return value>=32&&value<50?"good":value>=50&&value<=54?"warn":"bad";
}
class TelekomPanel extends HTMLElement{
 constructor(){super();this.attachShadow({mode:"open"});this.model=null;this.selected=null;this._timer=null;this._busy=false;this._active=new Set();this._closed=new Set();this._opened=new Set();this._message="";this._error="";this._lastSignature="";this._lastAttempt=0;this._fault=null;this._offer=null;this._offerSeen=new Set();this._offerChecks=new Set();}
 connectedCallback(){this.render();this.refresh();if(!this._timer)this._timer=setInterval(()=>this.refresh(),15000);}
 disconnectedCallback(){clearInterval(this._timer);this._timer=null;this._fault=null;this._offer=null;this._offerSeen.clear();this.shadowRoot.replaceChildren();}
 set hass(value){this._hass=value;if(this.isConnected&&!this.model&&!this._busy&&Date.now()-this._lastAttempt>15000)this.refresh();}
 get hass(){return this._hass;}
 set narrow(value){this._narrow=value;if(this.isConnected)this.render();}
 get narrow(){return this._narrow;}
 async refresh(force=false){
  if(!this.isConnected||!this.hass||this._busy||this._fault||this._offer)return;
  this._busy=true;this._lastAttempt=Date.now();
  try{
   const result=await this.hass.callWS({type:"telekom_hgw_ont/dashboard"});
   if(!this.isConnected||this._fault||this._offer)return;
   if(!result||!Array.isArray(result.entries))throw new Error("Érvénytelen válasz");
   const signature=JSON.stringify(result);
   this.model=result;this._error="";
   if(!result.entries.some(e=>e.entry_id===this.selected))this.selected=result.entries[0]?.entry_id||null;
   if(force||signature!==this._lastSignature){this._lastSignature=signature;this.render();}
   await this.maybeOffer();
  }catch(_err){this._error="Most nem sikerült frissíteni a Home Assistant adatait. A korábbi adatok nem feltétlenül frissek.";this.render();}
  finally{this._busy=false;}
 }
 button(text,handler,cls=""){const b=el("button",cls,text);b.type="button";b.addEventListener("click",handler);return b}
 link(text,href,primary=false){const a=el("a","button"+(primary?" primary":""),text);a.href=href;return a}
 choose(entry){this._fault=null;this._offer=null;this.selected=entry.entry_id;this._closed.clear();this._opened.clear();this.render();this.maybeOffer();}
 async downloadSupport(entry){
  if(!this.hass||!this.model?.entries?.some(e=>e.entry_id===entry.entry_id))return;
  try{
   const report=await this.hass.callWS({type:"telekom_hgw_ont/support_export",entry_id:entry.entry_id});
   if(!report||report.integration!=="telekom_hgw_ont"||report.export_schema!==1)throw new Error("Invalid report");
   const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
   try{
    const a=el("a");a.href=url;a.download="telekom-hgw-diagnosztika.json";a.click();
   }finally{setTimeout(()=>URL.revokeObjectURL(url),1000);}
   this._message="A biztonságos diagnosztikai fájl letöltve. Csak akkor küldd el a fejlesztőnek, ha szeretnéd.";
  }catch(_err){this._message="A diagnosztikai fájl most nem tölthető le."}
  this.render();
 }

 async control(entity,service,data={}){
  if(!entity.available||this._active.has(entity.entity_id)||!this.hass)return;
  const live=this.model?.entries?.find(e=>e.entry_id===this.selected)?.entities?.find(e=>e.entity_id===entity.entity_id);
  if(!live||!live.available||live.domain!==entity.domain)return;
  if(entity.domain==="switch"&&service==="turn_off"&&!window.confirm("Kikapcsolod ezt a Wi-Fi funkciót? A vezeték nélküli kapcsolat megszakadhat."))return;
  if(entity.domain==="button"&&!window.confirm("Biztosan újraindítod a modemet? Az internetkapcsolat átmenetileg megszakad."))return;
  this._active.add(entity.entity_id);this._message="Parancs küldése a Home Assistanton keresztül…";this.render();
  try{
   await this.hass.callService(entity.domain,service,{entity_id:entity.entity_id,...data});
   this._message="Parancs elküldve. A kijelzett állapot a következő ellenőrzött adatfrissítéskor változik.";
  }catch(_err){this._message="A művelet nem igazolható. Ellenőrizd az adatokat, ne ismételd meg automatikusan.";}
  finally{this._active.delete(entity.entity_id);this.render();if(this.isConnected)setTimeout(()=>this.refresh(true),1000);}
 }
 row(item){
  const r=el("div","row");r.append(el("span","label",item.name));
  const pending=this._active.has(item.entity_id);
  if(item.domain==="switch"){
   const on=item.value==="on";
   const b=this.button(on?"Bekapcsolva":item.available?"Kikapcsolva":"Nem elérhető",()=>this.control(item,on?"turn_off":"turn_on"),"toggle"+(on?" on":""));
   b.prepend(el("span","dot"));b.disabled=!item.available||pending;b.setAttribute("role","switch");b.setAttribute("aria-checked",String(on));r.append(b);
  }else if(item.domain==="button"){
   const b=this.button("Újraindítás",()=>this.control(item,"press"));b.disabled=!item.available||pending;r.append(b);
  }else if(item.domain==="select"){
   const s=el("select");s.setAttribute("aria-label",item.name);
   for(const option of item.options||[]){const o=el("option",null,option);o.value=option;o.selected=option===item.value;s.append(o)}
   s.disabled=!item.available||pending||!s.options.length;
   s.addEventListener("change",()=>this.control(item,"select_option",{option:s.value}));r.append(s);
  }else{r.append(el("span","value"+(item.available?"":" muted"),fmt(item.value,item.unit)))}
  return r;
 }
 card(title,items){if(!items.length)return null;const c=el("section","card");const head=el("div","card-head");head.append(el("h2",null,title));c.append(head);const list=el("div","rows");for(const item of items)list.append(this.row(item));c.append(list);return c}
 details(title,body,id,open=true){
  const d=el("details");d.open=this._opened.has(id)||(open&&!this._closed.has(id));const s=el("summary",null,title);d.append(s);const holder=el("div","body");holder.append(body);d.append(holder);
  d.addEventListener("toggle",()=>{if(d.open){this._closed.delete(id);this._opened.add(id)}else{this._closed.add(id);this._opened.delete(id)}});return d
 }
 table(headers,rows,renderCell){
  const sc=el("div","table-scroll");const table=el("table");const thead=el("thead"),tr=el("tr");
  for(const [label] of headers)tr.append(el("th",null,label));thead.append(tr);table.append(thead);
  const tbody=el("tbody");for(const row of rows){const t=el("tr");for(const [,key] of headers){const td=el("td","num");renderCell(td,row,key);t.append(td)}tbody.append(t)}table.append(tbody);sc.append(table);return sc;
 }
 channelTable(rows,id){
  const ds=id.startsWith("ds");
  const headers=[["CH","id"],["Frekvencia (MHz)","frequency_mhz"],["Jelszint (dBmV)","power_dbmv"],...(ds?[["SNR (dB)","snr_db"]]:[]),["Sávszél. (MHz)","bandwidth_mhz"],["Moduláció / profil","modulation"],["Zárolva","locked"]];
  if(rows.some(r=>r.corrected!==undefined||r.uncorrectable!==undefined)){headers.push(["Hibátlan","unerrored"],["Javított","corrected"],["Hibás","uncorrectable"])}
  return this.table(headers,rows,(td,row,key)=>{
   let v=row[key];
   if(key==="bandwidth_mhz")v=v??row.width_mhz;
   if(key==="modulation")v=v??row.modulation_31??row.modulation_profile??row.profile_id_31??row.type;
   if(key==="id")v=v??row.index;
   if(key==="power_dbmv"||key==="snr_db"){const col=signalClass(v,key==="snr_db"?"snr":ds?"ds":"us");td.append(el("span","metric "+col,fmt(v)));return}
   if(key==="locked"){td.append(el("span",v===true?"good":v===false?"bad":"neutral",v===true?"✓ Igen":v===false?"✗ Nem":"–"));return}
   td.textContent=fmt(v);
  });
 }
 interfaceTable(rows){
  const headers=[["Interfész","name"],["Állapot","status"],["Sebesség","speed"],["Vétel","rx_bytes"],["Adás","tx_bytes"],["RX hibák","rx_errors"],["TX hibák","tx_errors"]];
  return this.table(headers,rows,(td,row,key)=>{
   let v=row[key];
   if(key==="name")v=v??row.port;
   if(key==="status")v=v??row.carrier??row.up;
   td.textContent=fmt(v,key.endsWith("_bytes")?"B":key==="speed"&&typeof v==="number"?"Mbps":undefined)
  });
 }
 async maybeOffer(){
  const entry=this.model?.entries?.find(e=>e.entry_id===this.selected);
  if(!this.isConnected||!entry||!this.hass||this._fault||this._offer||this._offerSeen.has(entry.entry_id)||this._offerChecks.has(entry.entry_id))return;
  this._offerChecks.add(entry.entry_id);
  try{
   const result=await this.hass.callWS({type:"telekom_hgw_ont/fault_report",entry_id:entry.entry_id,action:"offer",contact:{},include_contact:false});
   if(!this.isConnected||this.selected!==entry.entry_id||this._fault||this._offer)return;
   if(result?.offer===true){this._offerSeen.add(entry.entry_id);this._offer={entry:entry.entry_id,busy:false,message:""};this.render();}
   else if(result?.offer===false)this._offerSeen.add(entry.entry_id);
  }catch(_err){/* Optional offer failure never interrupts modem monitoring. */}
  finally{this._offerChecks.delete(entry.entry_id)}
 }
 async answerOffer(edit){
  const offer=this._offer;if(!offer||offer.busy)return;offer.busy=true;this.render();
  try{
   const result=await this.hass.callWS({type:"telekom_hgw_ont/fault_report",entry_id:offer.entry,action:"dismiss",contact:{},include_contact:false});
   if(result?.offer!==false)throw new Error("Unconfirmed dismissal");
  }catch(_err){
   if(this._offer===offer){offer.busy=false;offer.message="A választás helyi mentése most nem sikerült. Bezárhatod a kérdést; később újra megjelenhet.";this.render()}
   return;
  }
  if(this._offer!==offer)return;
  this._offer=null;this.render();
  if(edit){const entry=this.model?.entries?.find(e=>e.entry_id===offer.entry);if(entry)await this.openFault(entry)}
 }
 offerPanel(){
  const offer=this._offer;const c=el("section","card fault offer-card");c.setAttribute("role","dialog");c.setAttribute("aria-label","Opcionális Telekom kapcsolattartási adatok");c.append(el("h2",null,"Telekom hibabejelentés – opcionális"),
   el("p",null,"Szeretnéd megadni a kapcsolattartási adataidat, hogy később gyorsabban elkészíthess egy hibabejelentést? Nem kötelező. Az adatok csak helyben tárolódnak, a HA mentései tartalmazhatják őket; nem küldjük el automatikusan."));
  if(offer.message)c.append(el("p","notice",offer.message));
  const yes=this.button("Adatok megadása",()=>this.answerOffer(true),"primary");
  const no=this.button("Most nem, ne kérdezd újra",()=>this.answerOffer(false));
  yes.disabled=no.disabled=offer.busy;c.append(yes,no);
  if(offer.message)c.append(this.button("Bezárás mentés nélkül",()=>{this._offer=null;this.render();}));
  return c;
 }
 async openFault(entry){
  if(this._fault||!this.hass||!this.model?.entries?.some(e=>e.entry_id===entry.entry_id))return;
  const draft={entry:entry.entry_id,contact:{},busy:true,include:false,preview:null,message:""};
  this._fault=draft;this.render();
  try{
   const result=await this.hass.callWS({type:"telekom_hgw_ont/fault_report",entry_id:draft.entry,action:"load",contact:{},include_contact:false});
   if(this._fault!==draft)return;draft.contact=result.contact||{};
  }catch(_err){if(this._fault===draft)draft.message="A mentett adatok most nem olvashatók. Személyes adatok nélkül is készíthető tervezet."}
  finally{if(this._fault===draft){draft.busy=false;this.render();}}
 }
 async faultAction(action,fields){
  const draft=this._fault;if(!draft||draft.busy)return;draft.busy=true;draft.message="";this.render();
  try{
   const result=await this.hass.callWS({type:"telekom_hgw_ont/fault_report",entry_id:draft.entry,action,contact:{},include_contact:false,...fields});
   if(this._fault!==draft)return;
   if(action==="preview"){
    if(typeof result.body!=="string"||typeof result.recipient!=="string"||typeof result.subject!=="string")throw new Error("Invalid preview");
    draft.preview={recipient:result.recipient,subject:result.subject,body:result.body};
    draft.message="Ez csak tervezet. Ellenőrizd és szerkeszd a szöveget, majd te magad küldd el.";
   }else{draft.contact=result.contact||{};draft.preview=null;draft.message=action==="save"?"Helyi kapcsolattartási adatok mentve.":"Helyi kapcsolattartási adatok törölve."}
  }catch(_err){if(this._fault===draft)draft.message="A művelet nem sikerült. Ellenőrizd az adatokat."}
  finally{if(this._fault===draft){draft.busy=false;this.render();}}
 }
 closeFault(){this._fault=null;this.render();this.refresh(true);}
 faultPanel(){
  const d=this._fault;if(!d)return null;
  const c=el("section","card fault");c.append(el("h2",null,"Telekom hibabejelentés"),
   el("p","notice","Opcionális, helyi tervezet. Semmi nem kerül automatikusan a Telekomhoz vagy a fejlesztőhöz. A mentett személyes adatok a Home Assistant helyi tárolójában és mentéseiben szerepelhetnek."));
  const close=this.button("Bezárás",()=>this.closeFault());c.append(close);
  if(d.message)c.append(el("p","notice",d.message));
  const contact=el("div","fault-fields");
  for(const [key,label,max] of [["mt_id","MT ügyfél-azonosító",64],["name","Név",120],["address","Telepítési cím",240],["phone","Visszahívási telefonszám",40],["email","Kapcsolattartó e-mail",160]]){
   const wrap=el("label",null,label);const input=el("input");input.type="text";input.maxLength=max;input.autocomplete="off";input.value=d.contact[key]||"";input.disabled=d.busy;
   input.addEventListener("input",()=>{d.contact[key]=input.value;});
   wrap.append(input);contact.append(wrap);
  }
  c.append(contact);
  const save=this.button("Adatok mentése helyben",()=>{if(window.confirm("Elmented az adatokat a Home Assistant helyi tárolójában? A mentések is tartalmazhatják."))this.faultAction("save",{contact:d.contact})});
  const del=this.button("Mentett adatok törlése",()=>{if(window.confirm("Törlöd a modemhez mentett személyes adatokat? A korábbi HA mentések másolatai megmaradhatnak."))this.faultAction("delete",{})});
  save.disabled=del.disabled=d.busy;c.append(save,del);
  const check=el("label","fault-check");const box=el("input");box.type="checkbox";box.checked=d.include;box.disabled=d.busy;
  box.addEventListener("change",()=>{d.include=box.checked;d.preview=null;this.render()});check.append(box,el("span",null,"A mentett kapcsolattartási adatok kerüljenek a tervezetbe"));c.append(check);
  const preview=this.button("Hibabejelentés előnézete",()=>this.faultAction("preview",{include_contact:d.include}),"primary");preview.disabled=d.busy;c.append(preview);
  if(d.preview){
   const fields=el("div","fault-fields");
   for(const [key,label,max] of [["recipient","Címzett",254],["subject","Tárgy",160],["body","Levél szövege (szerkeszthető)",100000]]){
    const wrap=el("label",null,label);const input=el(key==="body"?"textarea":"input");input.value=d.preview[key];input.maxLength=max;input.disabled=d.busy;
    if(key!=="body")input.type="text";input.autocomplete="off";
    input.addEventListener("input",()=>{if(d.preview)d.preview[key]=input.value});wrap.append(input);fields.append(wrap);
   }
   c.append(fields,el("p","muted","Ellenőrizd, hogy a saját kiegészítéseid ne tartalmazzanak jelszót vagy más fölösleges bizalmas adatot. A letöltött fájl személyes adatokat tartalmazhat."));
   c.append(this.button("Levél szövegének másolása",()=>this.copyFault()),this.button("Szerkeszthető szöveg letöltése (.txt)",()=>this.downloadFault()),this.button("Levéltervezet letöltése (.eml)",()=>this.downloadFaultEml()),this.button("Levélkezelő megnyitása",()=>this.openFaultMail()));
  }
  const link=this.link("Hivatalos Telekom online hibabejelentés","https://www.telekom.hu/lakossagi/ugyintezes/problemam-van");link.target="_blank";link.rel="noopener noreferrer";c.append(link);
  return c;
 }
 validFault(){
  const p=this._fault?.preview;
  if(!p||!/^[-A-Za-z0-9.!#$%&'*+/=?^_`{|}~]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$/.test(p.recipient)||/[\x00-\x1f\x7f]/.test(p.recipient+p.subject)||p.recipient.length>254||p.subject.length>160||p.body.length>100000){
   if(this._fault){this._fault.message="Ellenőrizd a címzettet, a tárgyat és a levél hosszát.";this.render()}return null;
  }return p;
 }
 async copyFault(){
  const p=this.validFault();if(!p||!window.confirm("Másolod az ellenőrzött tervezetet a vágólapra? A szöveg személyes adatokat is tartalmazhat."))return;
  try{
   await navigator.clipboard.writeText("Tárgy: "+p.subject+"\n\n"+p.body);
   if(this._fault)this._fault.message="A tervezet másolva. Illeszd be a saját levélkezelődbe.";
  }catch(_err){if(this._fault)this._fault.message="A vágólap nem érhető el. Jelöld ki és másold kézzel a tervezetet, vagy töltsd le a fájlt."}
  if(this._fault)this.render();
 }
 downloadFault(){
  const p=this.validFault();if(!p||!window.confirm("Letöltöd az ellenőrzött tervezetet? A fájl személyes adatokat is tartalmazhat."))return;
  const url=URL.createObjectURL(new Blob(["Címzett: "+p.recipient+"\nTárgy: "+p.subject+"\n\n"+p.body],{type:"text/plain;charset=utf-8"}));
  try{const a=el("a");a.href=url;a.download="telekom-hibabejelentes.txt";a.click()}finally{setTimeout(()=>URL.revokeObjectURL(url),1000)}
 }
 downloadFaultEml(){
  const p=this.validFault();if(!p||!window.confirm("Letöltöd az ellenőrzött, még el nem küldött levéltervezetet? A fájl személyes adatokat is tartalmazhat."))return;
  // RFC 2047 UTF-8 encoded words (never split a code point), RFC 2045 body.
  const encoder=new TextEncoder();
  const base64=bytes=>{let binary="";for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));return btoa(binary)};
  const words=[];let chunk="",length=0;
  for(const cp of p.subject){
   const size=encoder.encode(cp).length;
   if(length+size>42){words.push("=?UTF-8?B?"+base64(encoder.encode(chunk))+"?=");chunk="";length=0}
   chunk+=cp;length+=size;
  }
  if(chunk)words.push("=?UTF-8?B?"+base64(encoder.encode(chunk))+"?=");
  const body=base64(encoder.encode(p.body.replace(/\r\n|\r|\n/g,"\r\n"))).match(/.{1,76}/g)||[];
  const eml=["X-Unsent: 1","To: "+p.recipient,"Subject: "+words.join("\r\n "),"MIME-Version: 1.0",
   "Content-Type: text/plain; charset=UTF-8","Content-Transfer-Encoding: base64","",...body,""].join("\r\n");
  const url=URL.createObjectURL(new Blob([eml],{type:"message/rfc822"}));
  try{const a=el("a");a.href=url;a.download="telekom-hibabejelentes.eml";a.click()}finally{setTimeout(()=>URL.revokeObjectURL(url),1000)}
 }
 openFaultMail(){
  const p=this.validFault();if(!p||!window.confirm("Megnyitod a levélkezelőt a megadott címzettel? A levél szövegét másold át az előnézetből; a küldést neked kell jóváhagynod."))return;
  // No report body, subject or contact information in the mailto URL.
  const a=el("a");a.href="mailto:"+encodeURIComponent(p.recipient).replace("%40","@");a.click();
 }
 render(){
  const scroll=this.scrollTop;
  const style=el("style",null,CSS+"\n.fault{max-width:900px;margin:auto}.offer-card{max-width:620px;margin:8vh auto;padding:24px;box-shadow:0 6px 24px #0003}.fault-fields{display:grid;gap:12px;margin:15px 0}.fault-fields label{display:grid;gap:6px}.fault-fields input,.fault-fields textarea{font:inherit;color:var(--primary-text-color);background:var(--card-background-color,#fff);border:1px solid var(--divider-color,#aaa);border-radius:8px;padding:10px;box-sizing:border-box;width:100%}.fault-fields textarea{min-height:320px;resize:vertical}.fault-check{display:flex;align-items:center;gap:8px;margin:15px 0}.fault button,.fault .button{margin:5px}");
  const main=el("main");
  if(this._fault){main.append(this.faultPanel());this.shadowRoot.replaceChildren(style,main);return}
  if(this._offer){main.append(this.offerPanel());this.shadowRoot.replaceChildren(style,main);return}
  const header=el("header","header");const heading=el("div","heading");const titles=el("div");
  if(customElements.get("ha-menu-button")){const menu=el("ha-menu-button");menu.hass=this.hass;menu.narrow=this.narrow;heading.append(menu)}
  else if(this.narrow||this.hass?.dockedSidebar==="always_hidden"){const menu=this.button("☰",()=>this.dispatchEvent(new CustomEvent("hass-toggle-menu",{bubbles:true,composed:true})));menu.setAttribute("aria-label","Oldalsáv megnyitása");heading.append(menu)}
  titles.append(el("div","eyebrow","Helyi modemfelügyelet"),el("h1",null,"Telekom HGW és ONT"));heading.append(titles);header.append(heading);
  const toolbar=el("div","toolbar");toolbar.append(this.button("↻ Adatok frissítése",()=>this.refresh(true)),this.link("⚙️ Integráció beállításai",INTEGRATION,true));header.append(toolbar);main.append(header);
  if(this._error)main.append(el("div","notice error",this._error));
  if(!this.model){main.append(el("section","card empty","Modemadatok betöltése…"));this.shadowRoot.replaceChildren(style,main);return}
  const entries=this.model.entries;
  if(!entries.length){main.append(el("section","card empty","Nincs aktív Telekom modem. Adj hozzá egy modemet az Integrációk beállításaiban."));this.shadowRoot.replaceChildren(style,main);return}
  if(entries.length>1){const tabs=el("nav","tabs");tabs.setAttribute("aria-label","Modem kiválasztása");for(const e of entries){const b=this.button(e.title,()=>this.choose(e),e.entry_id===this.selected?"selected":"");b.setAttribute("aria-pressed",String(e.entry_id===this.selected));tabs.append(b)}main.append(tabs)}
  const entry=entries.find(e=>e.entry_id===this.selected)||entries[0];
  const hero=el("section","hero");const hh=el("div","hero-head");const title=el("div");title.append(el("div","eyebrow",entry.model_name),el("h2",null,entry.title));hh.append(title);
  const f=entry.freshness||{};const stat={fresh:["Friss modemadat","good"],failed:["Utolsó lekérdezés sikertelen","warn"],stale:["30 percnél régebbi adat","bad"],pending:["Gyári visszaállítás után újracsatlakozás kell","warn"],missing:["Nincs sikeres adat","neutral"]}[this._error?"failed":f.status]||["Nincs adat","neutral"];
  hh.append(el("span","status "+stat[1],stat[0]));hero.append(hh);
  const age=Number.isFinite(f.age_seconds)?Math.floor(f.age_seconds/60):null;
  hero.append(el("p","muted","Utolsó sikeres lekérdezés: "+fmt(f.timestamp)+(age!==null?" ("+age+" perce)":"")));
  if(entry.pending)hero.append(el("p","notice","A gyári visszaállítás után az integráció beállításainál csatlakozz újra az aktuális admin adatokkal."));
  const kpis=el("div","kpis");let count=0;
  for(const key of PRIORITY){const item=entry.entities.find(i=>i.key===key&&i.available&&["sensor","binary_sensor"].includes(i.domain));if(!item||count>=6)continue;const box=el("div","kpi");box.append(el("span",null,item.name),el("strong",null,fmt(item.value,item.unit)));kpis.append(box);count++}
  if(count)hero.append(kpis);if(entry.device_id)hero.append(this.link("Eszköz adatlapja →","/config/devices/device/"+encodeURIComponent(entry.device_id)));
  hero.append(this.button("Diagnosztikai napló letöltése",()=>this.downloadSupport(entry)));
  hero.append(this.button("Telekom hibabejelentés",()=>this.openFault(entry),"primary"));
  main.append(hero);
  if(this._message)main.append(el("div","action-message",this._message));
  const sections=el("div","grid");
  for(const name of ["overview","controls","wifi","optical","docsis","network","traffic"]){
   let items=entry.entities.filter(i=>i.group===name);
   if(name==="controls")items=items.filter(i=>i.domain!=="select");
   if(name!=="controls")items=items.filter(i=>i.available);
   const card=this.card(LABELS[name],items);if(card)sections.append(card);
  }
  if(sections.childElementCount)main.append(sections);
  const tables=el("section","details-wrap");
  for(const id of ["ds30","ds31","us30","us31"]){
   const rows=entry.channels?.[id]||[];if(!rows.length)continue;
   const body=el("div");body.append(this.channelTable(rows,id));const leg=el("div","legend");
   for(const [cls,text] of id.startsWith("ds")?[["good","● Jelszint: −8…+8 dBmV"],["warn","● ±8…±12 dBmV"],["bad","● ±12 fölött"],["good","● SNR ≥36 dB"],["bad","● SNR <36 dB"]]:[["good","● 32…49,9 dBmV"],["warn","● 50…54 dBmV"],["bad","● 32 alatt vagy 54 fölött"]])leg.append(el("span",cls,text));
   body.append(leg);tables.append(this.details(DOCSIS_TITLES[id]+" · "+rows.length+" csatorna",body,id,true));
  }
  const clients=entry.clients;
  if(clients){
   const body=el("div");
   if(clients.status==="available"||clients.status==="stale"){
    if(clients.status==="stale")body.append(el("p","notice","A klienslista a legutóbbi sikeres modemlekérdezésből származik, a kapcsolatok állapota azóta változhatott."));
    const rows=clients.rows||[];
    body.append(el("p","muted","A modem saját klienslistája · "+rows.length+" bejegyzés · "+(clients.online_count===null?"Aktivitás nem ellenőrizhető":(clients.online_count??0)+" igazoltan aktív")+". Az ismeretlen állapot nem jelent automatikusan lekapcsolt eszközt."));
    if(rows.length){
     const headers=[["Állapot","online"],["Eszköz neve","hostname"],["IPv4","ipv4"],["MAC-cím","mac"],["Csatlakozás","interface"],["Kapcsolódás időtartama","connected_seconds"],["Állapotváltozás (modem órája)","activity_changed_at"],["Bérlet lejárata","expires_seconds"],["IPv6","ipv6"],["IPv6 link-local","ipv6_link_local"]];
     body.append(this.table(headers,rows,(td,row,key)=>{
      if(key==="online"){const v=row[key];td.append(el("span",v===true?"good":v===false?"bad":"neutral",v===true?"● Aktív":v===false?"● Nem aktív":"– Ismeretlen"));return}
      td.textContent=key==="activity_changed_at"&&!missing(row[key])?String(row[key]):fmt(row[key],key.endsWith("_seconds")?"s":undefined);
     }));
    }else body.append(el("p","muted","A sikeresen beolvasott modemlista üres."));
   }else if(clients.status==="unsupported")body.append(el("p","muted","Ennél a modemmodellnél a klienslista natív lekérdezése még nincs ellenőrizve. Nem keresünk eszközöket a hálózaton."));
   else body.append(el("p","muted","A modem klienslistája most nem olvasható vagy nem érhető el. Ez nem jelenti azt, hogy nincs csatlakozott eszköz."));
   tables.append(this.details("Csatlakozott eszközök"+((clients.status==="available"||clients.status==="stale")?" · "+(clients.rows||[]).length+" bejegyzés":""),body,"clients",true));
  }
  if(entry.interfaces?.length)tables.append(this.details("Ethernet-portok és interfészek",this.interfaceTable(entry.interfaces),"interfaces",true));
  if(Array.isArray(entry.nat_rules)&&entry.nat_rules.length){
   const headers=[["Szabály","description"],["Protokoll","protocol"],["Külső port","external_port"],["Belső IP","internal_client"],["Belső port","internal_port"],["Engedélyezve","enabled"],["Állapot","status"]];
   const body=el("div");body.append(this.table(headers,entry.nat_rules,(td,row,key)=>{let v=row[key];if(key==="description")v=v??row.name;if(key==="external_port"&&row.external_port_end&&row.external_port_end!==row.external_port)v=String(v)+"–"+row.external_port_end;td.textContent=fmt(v)}));
   body.append(el("p","muted","A táblázat a modem által jelentett konfigurációt mutatja, nem a külső internetes elérhetőséget."));
   tables.append(this.details("Porttovábbítási szabályok · "+entry.nat_rules.length,body,"nat",true));
  }
  if(entry.measurements?.length){
   const rows=el("div","rows");for(const m of entry.measurements)rows.append(this.row({name:m.name,value:m.value,unit:m.unit,available:true,domain:"sensor"}));
   tables.append(this.details("Tápfeszültség és hőmérséklet",rows,"measurements",true));
  }
  if(entry.events?.length){
   const body=el("div","events");for(const l of [...entry.events].reverse())body.append(el("div","line",l));tables.append(this.details("Modem eseménynapló · "+entry.events.length+" legutóbbi",body,"events",true));
  }
  // The 3896 legacy channel selectors are local views, not modem controls.
  // Keep the HA entities untouched and only omit a view from this panel when
  // its corresponding full table already appears above.
  const duplicateChannelView=i=>entry.model==="sagemcom_fast3896"&&i.domain==="select"&&(
   (i.key==="ds30_channels_view"&&!!entry.channels?.ds30?.length)||
   (i.key==="ds31_channels_view"&&!!entry.channels?.ds31?.length)||
   (i.key==="us_channels_view"&&!!(entry.channels?.us30?.length||entry.channels?.us31?.length))
  );
  const other=entry.entities.filter(i=>i.available&&!duplicateChannelView(i)&&(i.group==="events"||i.group==="interfaces"||i.group==="details"||i.domain==="select"));
  if(other.length){const body=el("div","rows");for(const i of other)body.append(this.row(i));tables.append(this.details("További diagnosztikai adatok",body,"other",false))}
  if(tables.childElementCount)main.append(tables);
  main.append(el("p","footer","Helyi Home Assistant entitások és a legutóbbi modemlekérdezés. A név, jelszó, titkosítás, porttovábbítás, DMZ és gyári visszaállítás az integráció fogaskerék / Konfigurálás menüjében kezelhető, az adott modell támogatása szerint."));
  this.shadowRoot.replaceChildren(style,main);this.scrollTop=scroll;
 }
}
if(!customElements.get(TAG))customElements.define(TAG,TelekomPanel);
