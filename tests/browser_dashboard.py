"""Headless Chromium smoke test using only synthetic HA snapshots; no network."""
from pathlib import Path
import os
from playwright.sync_api import sync_playwright

PANEL=Path(__file__).resolve().parents[1]/"custom_components/telekom_hgw_ont/www/panel.js"

def item(key,name,v,unit="",domain="sensor",group="overview",eid=None):
    return {"key":key,"name":name,"value":v,"unit":unit,"domain":domain,"group":group,"entity_id":eid or domain+".synthetic_"+key,"available":True}

snapshot={"version":"0.1.1","entries":[
 {"entry_id":"first","title":"Kábelmodem · teszt","model":"sagemcom_fast3896","model_name":"Sagemcom F@st 3896","device_id":"devicefirst","pending":False,
 "freshness":{"status":"fresh","timestamp":"2026-01-01T10:00:00+00:00","age_seconds":12},
 "entities":[item("cable_link","Kábelkapcsolat","on",domain="binary_sensor"),item("docsis_status","DOCSIS állapot","OPERATIONAL"),item("uptime","Modem üzemidő","45231","s"),item("snr_min","Legalacsonyabb SNR","41","dB",group="docsis"),item("wifi24_control","Wi-Fi 2,4 GHz","on",domain="switch",group="controls",eid="switch.renamed_by_owner"),item("restart","Modem újraindítása","unknown",domain="button",group="controls"),item("memory_used","Memória","30","%",group="details")],
 "channels":{"ds30":[{"id":1,"frequency_mhz":378,"power_dbmv":3.4,"snr_db":35,"locked":True,"corrected":0,"uncorrectable":0}],"ds31":[{"id":160,"frequency_mhz":737,"power_dbmv":-9,"snr_db":41,"locked":True}],"us30":[{"id":1,"power_dbmv":44.3,"locked":True}],"us31":[{"id":7,"power_dbmv":None,"locked":True}]},
 "interfaces":[{"name":"LAN 1","status":"Connected","speed":1000,"rx_bytes":1234567,"tx_bytes":987654}],"measurements":[{"name":"Tápfeszültség","value":12.2,"unit":"V"}],"events":["Ranging failure"]},
 {"entry_id":"second","title":"Optikai · teszt","model":"kaon_pg2380g","model_name":"KAON PG2380G","device_id":"devicesecond","pending":False,
 "freshness":{"status":"stale","timestamp":"2026-01-01T08:00:00+00:00","age_seconds":3600},
 "entities":[item("pon_status","Optikai kapcsolat","Up"),item("rx_power","Optikai vételi jelszint","-19.3","dBm",group="optical"),item("temperature","Hőmérséklet","24.5","°C",group="optical")],
 "channels":{},"interfaces":[],"measurements":[],"events":[]}
]}
with sync_playwright() as pw:
 browser=pw.chromium.launch(executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
 page=browser.new_page(viewport={"width":1280,"height":920})
 page.set_content("<html><body style='margin:0'><telekom-hgw-ont-panel></telekom-hgw-ont-panel></body></html>")
 page.add_script_tag(path=str(PANEL))
 page.evaluate("""snapshot=>{window.calls=[];window.snap=snapshot;const p=document.querySelector('telekom-hgw-ont-panel');p.hass={callWS:async(msg)=>{window.calls.push(['ws',msg.type]);return window.snap},callService:async(...a)=>{window.calls.push(['service',...a])}}}""",snapshot)
 page.get_by_text("Friss modemadat",exact=True).wait_for()
 assert page.get_by_text("DS 3.0 · Letöltési csatornák (SC-QAM) · 1 csatorna",exact=True).count()==1
 row=page.locator("tbody tr").first
 assert row.locator(".good",has_text="3,4").count()==1
 assert row.locator(".bad",has_text="35").count()==1
 page.get_by_text("US 3.1 · Feltöltési csatornák (OFDMA) · 1 csatorna",exact=True).wait_for()
 assert page.get_by_text("Ranging failure",exact=True).count()==1
 # Reject WiFi disable confirmation: no HA service call.
 page.once("dialog",lambda d:d.dismiss())
 page.get_by_role("switch").click()
 assert len(page.evaluate("window.calls.filter(c=>c[0]==='service')"))==0
 page.once("dialog",lambda d:d.accept())
 page.get_by_role("switch").click()
 calls=page.evaluate("window.calls.filter(c=>c[0]==='service')")
 assert calls==[["service","switch","turn_off",{"entity_id":"switch.renamed_by_owner"}]],calls
 # Other model tab has genuinely different fields and stale status; no DS table.
 page.get_by_role("button",name="Optikai · teszt").click()
 page.get_by_text("30 percnél régebbi adat",exact=True).wait_for()
 assert page.get_by_text("Optikai vételi jelszint",exact=True).count()>=1
 assert not page.get_by_text("DS 3.0 · Letöltési csatornák (SC-QAM) · 1 csatorna",exact=True).count()
 page.set_viewport_size({"width":412,"height":850})
 page.evaluate("document.querySelector('telekom-hgw-ont-panel').narrow=true")
 page.get_by_role("button",name="Kábelmodem · teszt").click()
 page.get_by_text("DS 3.0 · Letöltési csatornák (SC-QAM) · 1 csatorna",exact=True).wait_for()
 assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 2")
 assert page.evaluate("document.querySelector('telekom-hgw-ont-panel').shadowRoot.querySelector('.table-scroll').scrollWidth > document.querySelector('telekom-hgw-ont-panel').shadowRoot.querySelector('.table-scroll').clientWidth")
 browser.close()
print("Chromium: multi-device navigation, DS/US tables, SNR independent color, mobile overflow, stale indicator, renamed entity service routing and confirmation PASS")
