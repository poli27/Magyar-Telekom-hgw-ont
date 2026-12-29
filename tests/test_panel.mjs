/* DOM contract smoke test of actual shipped panel JS; no browser/device/network. */
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import vm from "node:vm";
class Node {
 constructor(tag="element"){this.tagName=tag;this.children=[];this.className="";this._text="";this.attrs={};this.handlers={};this.style={};this.scrollTop=0;this.isConnected=true;}
 set textContent(x){this._text=String(x);this.children=[];}
 get textContent(){return this._text+this.children.map(c=>c.textContent).join("");}
 append(...c){this.children.push(...c);}
 prepend(...c){this.children.unshift(...c);}
 replaceChildren(...c){this.children=[...c];this._text="";}
 get childElementCount(){return this.children.length;}
 setAttribute(k,v){this.attrs[k]=String(v);}
 click(){this.clicked=true;}
 addEventListener(k,v){this.handlers[k]=v;}
 dispatchEvent(e){this.event=e;}
 get options(){return this.children.filter(n=>n.tagName==="option");}
 attachShadow(){this.shadowRoot=new Node("shadow");return this.shadowRoot;}
}
const registry=new Map();
let confirm=false;let exported=null;
const context=vm.createContext({
 HTMLElement:Node,document:{createElement:t=>new Node(t)},customElements:{get:k=>registry.get(k),define:(k,v)=>registry.set(k,v)},
 window:{confirm:()=>confirm},setInterval:()=>1,clearInterval:()=>{},setTimeout:()=>1,CustomEvent:class {},
 console,Date,Number,Math,JSON,String,Array,Set,TextEncoder,btoa,Blob:class {constructor(parts){this.parts=parts;}},URL:{createObjectURL:blob=>{exported=blob.parts[0];return "blob:support"},revokeObjectURL:()=>{}}
});
const js=await readFile(new URL("../custom_components/telekom_hgw_ont/www/panel.js",import.meta.url),"utf8");
vm.runInContext(js,context);
const Panel=registry.get("telekom-hgw-ont-panel");
assert(Panel);
const make=(key,name,value,group="overview",domain="sensor",eid=null)=>({key,name,value,group,domain,entity_id:eid??domain+".dummy_"+key,available:true});
const wifi=make("wifi24_control","Wi-Fi 2,4 GHz","on","controls","switch","switch.user_renamed");
const legacy=[
 make("ds30_channels_view","DS30 legacy selector","CH 1","controls","select"),
 make("ds31_channels_view","DS31 legacy selector","CH 160","controls","select"),
 make("us_channels_view","US legacy selector","CH 1","controls","select"),
];
const otherSelect=make("custom_view","Nonduplicate local selector","sample","details","select");
const otherSensor=make("custom_details","Nonduplicate diagnostic","123","details","sensor");
const first={entry_id:"first",title:"Kábelmodem",model_name:"Sagemcom F@st 3896",model:"sagemcom_fast3896",
 freshness:{status:"fresh",timestamp:"2026-01-01T10:00:00+00:00",age_seconds:90},pending:false,device_id:"dummyid",
 entities:[wifi,make("ds_locked","Letöltési csatornák","26","docsis"),...legacy,otherSelect,otherSensor],
 channels:{ds30:[{id:1,locked:true,frequency_mhz:378,power_dbmv:3.4,snr_db:35}],ds31:[{id:160,locked:true,power_dbmv:-9,snr_db:41}],us30:[{id:1,locked:true,power_dbmv:44.3}],us31:[{id:7,locked:true,power_dbmv:null}]},
 interfaces:[{name:"LAN 1",speed:1000,rx_bytes:1000}],measurements:[{name:"Tápfeszültség",value:12.1,unit:"V"}],events:["Ranging timeout"],nat_rules:[{description:"Dummy rule",external_port:80,internal_port:8080,enabled:true,protocol:"TCP",internal_client:"192.168.10.99"}]};
const second={entry_id:"second",title:"ONT",model_name:"KAON PG2380G",model:"kaon_pg2380g",
 freshness:{status:"stale",timestamp:"2026-01-01T09:00:00+00:00",age_seconds:3600},pending:false,
 clients:{status:"stale",online_count:1,rows:[{hostname:"Example-PC",ipv4:"192.0.2.10",mac:"02:00:00:00:00:01",interface:"Ethernet Port1",online:true,connected_seconds:106,ipv6:"2001:db8::1"}]},
 entities:[make("rx_power","Optikai vételi jelszint","-19.3","optical")],channels:{},interfaces:[],events:[],measurements:[]};
const calls=[];
const panel=new Panel();
panel._hass={callWS:async message=>{calls.push(["ws",message.type,message.entry_id]);if(message.type==="telekom_hgw_ont/support_export")return {integration:"telekom_hgw_ont",export_schema:1,support_events:[]};return {entries:[first,second]}},callService:async(...a)=>calls.push(["service",...a])};
await panel.refresh(true);
const walk=(n,fn)=>[...(fn(n)?[n]:[]),...n.children.flatMap(c=>walk(c,fn))];
assert.match(panel.shadowRoot.textContent,/Friss modemadat/);
assert(panel.shadowRoot.textContent.includes("Diagnosztikai napló letöltése"));
await panel.downloadSupport(first);
assert.equal(JSON.parse(exported).integration,"telekom_hgw_ont");
assert.deepEqual(calls.find(c=>c[1]==="telekom_hgw_ont/support_export"),["ws","telekom_hgw_ont/support_export","first"]);
for(const s of ["DS 3.0","DS 3.1","US 3.0","US 3.1","Ethernet-portok","Tápfeszültség","Ranging timeout","Dummy rule"])assert(panel.shadowRoot.textContent.includes(s),s);
assert.equal(walk(panel.shadowRoot,n=>n.className==="metric good"&&n.textContent==="3,4").length,1);
assert.equal(walk(panel.shadowRoot,n=>n.className==="metric bad"&&n.textContent==="35").length,1);
assert.equal(walk(panel.shadowRoot,n=>n.className==="metric warn"&&n.textContent==="-9").length,1);
for(const item of legacy)assert(!panel.shadowRoot.textContent.includes(item.name),item.name);
assert(panel.shadowRoot.textContent.includes("Nonduplicate local selector"));
assert(panel.shadowRoot.textContent.includes("Nonduplicate diagnostic"));
assert.equal(first.entities.filter(i=>i.domain==="select").length,4);
// No full DS3.1 table: legacy selector remains visible as a fallback.
const saved=first.channels.ds31;first.channels.ds31=[];
panel.render();
assert(panel.shadowRoot.textContent.includes("DS31 legacy selector"));
assert(!panel.shadowRoot.textContent.includes("DS30 legacy selector"));
assert(!panel.shadowRoot.textContent.includes("US legacy selector"));
first.channels.ds31=saved;
panel.render();
assert(!panel.shadowRoot.textContent.includes("DS31 legacy selector"));
await panel.control(wifi,"turn_off");
assert.equal(calls.filter(c=>c[0]==="service").length,0);
confirm=true;
await panel.control(wifi,"turn_off");
assert.deepEqual(JSON.parse(JSON.stringify(calls.filter(c=>c[0]==="service"))),[["service","switch","turn_off",{entity_id:"switch.user_renamed"}]]);
// Exact same entity key on a non-3896 modem is never suppressed.
second.entities.push(legacy[0]);second.channels.ds30=[{id:2,locked:true}];
panel.choose(second);
assert(panel.shadowRoot.textContent.includes("DS30 legacy selector"));
second.entities.pop();delete second.channels.ds30;panel.render();
assert.match(panel.shadowRoot.textContent,/30 percnél régebbi adat/);
assert.match(panel.shadowRoot.textContent,/Optikai vételi jelszint/);
assert(!panel.shadowRoot.textContent.includes("DS 3.0"));
for(const s of ["Csatlakozott eszközök","Example-PC","192.0.2.10","02:00:00:00:00:01","Ethernet Port1","2001:db8::1","Aktív"])assert(panel.shadowRoot.textContent.includes(s),s);
await panel.control(wifi,"turn_off");
assert.equal(calls.filter(c=>c[0]==="service").length,1);
console.log("Panel JS DOM contract: actual rendering, model navigation, independent SNR/power grades, NAT table, stale indicator and guarded correct entity service PASS");

// Actual fault-report UI entry point: only the explicit button requests the
// profile; preview excludes saved contact by default; local draft only.
const faultCalls=[];
let mailbox={recipient:"ugyfelszolgalat@telekom.hu",subject:"Example report",body:"Technical example only",includes_contact:false};
panel._hass.callWS=async msg=>{
 if(msg.type==="telekom_hgw_ont/fault_report"){
  faultCalls.push(JSON.parse(JSON.stringify(msg)));
  if(msg.action==="load")return {contact:{name:"Example Person",mt_id:"EXAMPLE-MT"}};
  if(msg.action==="preview")return {...mailbox,body:mailbox.body+(msg.include_contact?"\nExample Person":"")};
  if(msg.action==="save")return {contact:msg.contact};
  if(msg.action==="delete")return {contact:{}};
 }return {entries:[first,second]};
};
assert.equal(faultCalls.length,0);
const faultButton=walk(panel.shadowRoot,n=>n.tagName==="button"&&n.textContent==="Telekom hibabejelentés")[0];
assert(faultButton);
await faultButton.handlers.click();
assert.equal(faultCalls.length,1);assert.equal(faultCalls[0].action,"load");assert.equal(faultCalls[0].entry_id,"second");
const previewButton=()=>walk(panel.shadowRoot,n=>n.tagName==="button"&&n.textContent==="Hibabejelentés előnézete")[0];
await previewButton().handlers.click();
assert.equal(faultCalls.at(-1).include_contact,false);
assert.equal(panel._fault.preview.body,"Technical example only");
const contactCheckbox=walk(panel.shadowRoot,n=>n.tagName==="input"&&n.type==="checkbox")[0];
contactCheckbox.checked=true;contactCheckbox.handlers.change();
await previewButton().handlers.click();
assert.equal(faultCalls.at(-1).include_contact,true);
assert.match(panel._fault.preview.body,/Example Person/);
const bodyField=walk(panel.shadowRoot,n=>n.tagName==="textarea")[0];bodyField.value="Edited technical preview";
bodyField.handlers.input();assert.equal(panel._fault.preview.body,"Edited technical preview");
confirm=false;exported=null;panel.downloadFault();assert.equal(exported,null);
confirm=true;panel.downloadFault();assert.match(exported,/Edited technical preview/);assert.doesNotMatch(exported,/Example Person/);
panel._fault.preview.subject="Árvíztűrő tükörfúrógép ".repeat(4);
panel._fault.preview.body="Műszaki adatok\nSzerkesztett szöveg";
exported=null;panel.downloadFaultEml();
assert.match(exported,/^X-Unsent: 1\r\nTo: ugyfelszolgalat@telekom.hu\r\nSubject: =\?UTF-8\?B\?/);
assert.match(exported,/Content-Transfer-Encoding: base64\r\n\r\n/);
const [headers,encodedBody]=exported.split("\r\n\r\n");
const decodedBody=Buffer.from(encodedBody.replace(/\r\n/g,""),"base64").toString("utf8");
assert.equal(decodedBody,"Műszaki adatok\r\nSzerkesztett szöveg");
const subject=Array.from(headers.matchAll(/=\?UTF-8\?B\?([^?]+)\?=/g),x=>Buffer.from(x[1],"base64").toString("utf8")).join("");
assert.equal(subject,panel._fault.preview.subject);
for(const value of ["test@example.invalid\r\nBcc: other@example.invalid","test@example.invalid?bcc=x"]){
 panel._fault.preview.recipient=value;exported=null;panel.downloadFaultEml();assert.equal(exported,null);
}
panel._fault.preview.recipient="ugyfelszolgalat@telekom.hu";
panel._fault.preview.subject="test\r\nBcc: other@example.invalid";exported=null;panel.downloadFaultEml();assert.equal(exported,null);
const before=faultCalls.length;await panel.refresh(true);assert.equal(faultCalls.length,before);
panel.closeFault();assert.equal(panel._fault,null);assert(!panel.shadowRoot.textContent.includes("Example Person"));
console.log("Fault report panel DOM contract: explicit contact load, opt-in preview, editable draft, confirmed local download, close clears draft PASS");
const seenOfferCalls=[],dismissed=new Set();
const upgraded=new Panel();
upgraded._hass={callWS:async msg=>{
 if(msg.type==="telekom_hgw_ont/dashboard")return {entries:[first,second]};
 seenOfferCalls.push(JSON.parse(JSON.stringify(msg)));
 if(msg.action==="offer")return {offer:!dismissed.has(msg.entry_id)};
 if(msg.action==="dismiss"){dismissed.add(msg.entry_id);return {offer:false}}
 if(msg.action==="load")return {contact:{}};
 throw new Error("unexpected request");
}};
await upgraded.refresh(true);
assert.equal(upgraded._offer.entry,"first");
assert.equal(seenOfferCalls.length,1);
assert.match(upgraded.shadowRoot.textContent,/Most nem, ne kérdezd újra/);
await upgraded.refresh(true);assert.equal(seenOfferCalls.length,1);
await upgraded.answerOffer(false);
assert.equal(upgraded._offer,null);assert(dismissed.has("first"));
await upgraded.refresh(true);assert.equal(seenOfferCalls.filter(c=>c.action==="offer"&&c.entry_id==="first").length,1);
upgraded.selected="second";await upgraded.maybeOffer();
assert.equal(upgraded._offer.entry,"second");assert.equal(seenOfferCalls.filter(c=>c.action==="offer"&&c.entry_id==="second").length,1);
await upgraded.answerOffer(true);
assert.equal(upgraded._offer,null);assert.equal(upgraded._fault.entry,"second");assert(dismissed.has("second"));
upgraded.closeFault();
const reopened=new Panel();reopened._hass=upgraded._hass;await reopened.refresh(true);assert.equal(reopened._offer,null);
reopened.selected="second";await reopened.maybeOffer();assert.equal(reopened._offer,null);
assert.equal(seenOfferCalls.filter(c=>c.action==="load").length,1);
console.log("Optional first-use offer: one selected entry at a time, persisted decline, explicit contact editor, no repeat after reopening PASS");
