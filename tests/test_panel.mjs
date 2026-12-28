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
 addEventListener(k,v){this.handlers[k]=v;}
 dispatchEvent(e){this.event=e;}
 get options(){return this.children.filter(n=>n.tagName==="option");}
 attachShadow(){this.shadowRoot=new Node("shadow");return this.shadowRoot;}
}
const registry=new Map();
let confirm=false;
const context=vm.createContext({
 HTMLElement:Node,document:{createElement:t=>new Node(t)},customElements:{get:k=>registry.get(k),define:(k,v)=>registry.set(k,v)},
 window:{confirm:()=>confirm},setInterval:()=>1,clearInterval:()=>{},setTimeout:()=>1,CustomEvent:class {},
 console,Date,Number,Math,JSON,String,Array,Set
});
const js=await readFile(new URL("../custom_components/telekom_hgw_ont/www/panel.js",import.meta.url),"utf8");
vm.runInContext(js,context);
const Panel=registry.get("telekom-hgw-ont-panel");
assert(Panel);
const make=(key,name,value,group="overview",domain="sensor",eid=null)=>({key,name,value,group,domain,entity_id:eid??domain+".dummy_"+key,available:true});
const wifi=make("wifi24_control","Wi-Fi 2,4 GHz","on","controls","switch","switch.user_renamed");
const first={entry_id:"first",title:"Kábelmodem",model_name:"Sagemcom F@st 3896",model:"sagemcom_fast3896",
 freshness:{status:"fresh",timestamp:"2026-01-01T10:00:00+00:00",age_seconds:90},pending:false,device_id:"dummyid",
 entities:[wifi,make("ds_locked","Letöltési csatornák","26","docsis")],
 channels:{ds30:[{id:1,locked:true,frequency_mhz:378,power_dbmv:3.4,snr_db:35}],ds31:[{id:160,locked:true,power_dbmv:-9,snr_db:41}],us30:[{id:1,locked:true,power_dbmv:44.3}],us31:[{id:7,locked:true,power_dbmv:null}]},
 interfaces:[{name:"LAN 1",speed:1000,rx_bytes:1000}],measurements:[{name:"Tápfeszültség",value:12.1,unit:"V"}],events:["Ranging timeout"],nat_rules:[{description:"Dummy rule",external_port:80,internal_port:8080,enabled:true,protocol:"TCP",internal_client:"192.168.10.99"}]};
const second={entry_id:"second",title:"ONT",model_name:"KAON PG2380G",model:"kaon_pg2380g",
 freshness:{status:"stale",timestamp:"2026-01-01T09:00:00+00:00",age_seconds:3600},pending:false,
 entities:[make("rx_power","Optikai vételi jelszint","-19.3","optical")],channels:{},interfaces:[],events:[],measurements:[]};
const calls=[];
const panel=new Panel();
panel._hass={callWS:async message=>{calls.push(["ws",message.type]);return {entries:[first,second]}},callService:async(...a)=>calls.push(["service",...a])};
await panel.refresh(true);
const walk=(n,fn)=>[...(fn(n)?[n]:[]),...n.children.flatMap(c=>walk(c,fn))];
assert.match(panel.shadowRoot.textContent,/Friss modemadat/);
for(const s of ["DS 3.0","DS 3.1","US 3.0","US 3.1","Ethernet-portok","Tápfeszültség","Ranging timeout","Dummy rule"])assert(panel.shadowRoot.textContent.includes(s),s);
assert.equal(walk(panel.shadowRoot,n=>n.className==="metric good"&&n.textContent==="3,4").length,1);
assert.equal(walk(panel.shadowRoot,n=>n.className==="metric bad"&&n.textContent==="35").length,1);
assert.equal(walk(panel.shadowRoot,n=>n.className==="metric warn"&&n.textContent==="-9").length,1);
await panel.control(wifi,"turn_off");
assert.equal(calls.filter(c=>c[0]==="service").length,0);
confirm=true;
await panel.control(wifi,"turn_off");
assert.deepEqual(JSON.parse(JSON.stringify(calls.filter(c=>c[0]==="service"))),[["service","switch","turn_off",{entity_id:"switch.user_renamed"}]]);
panel.choose(second);
assert.match(panel.shadowRoot.textContent,/30 percnél régebbi adat/);
assert.match(panel.shadowRoot.textContent,/Optikai vételi jelszint/);
assert(!panel.shadowRoot.textContent.includes("DS 3.0"));
await panel.control(wifi,"turn_off");
assert.equal(calls.filter(c=>c[0]==="service").length,1);
console.log("Panel JS DOM contract: actual rendering, model navigation, independent SNR/power grades, NAT table, stale indicator and guarded correct entity service PASS");
