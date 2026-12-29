"""Offline regression: actual sensor platform setup, modeled HA registry APIs."""
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
import asyncio
import importlib
import sys
import types
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]/"custom_components"/"telekom_hgw_ont"/"models"/"sagemcom_fast3896"
PKG="bridge_registry_test_model"
DOMAIN="telekom_hgw_ont"

@dataclass(frozen=True,kw_only=True)
class Description:
    key:str
    name:str|None=None
    translation_key:str|None=None
    device_class:str|None=None
    state_class:str|None=None
    native_unit_of_measurement:str|None=None
    suggested_display_precision:int|None=None
    suggested_unit_of_measurement:str|None=None
    entity_category:str|None=None
    icon:str|None=None
    entity_registry_visible_default:bool=True
    entity_registry_enabled_default:bool=True

class Hider(str,Enum):
    INTEGRATION="integration"
    USER="user"

class CoordEntity:
    def __init__(self,coord):self.coordinator=coord
    @classmethod
    def __class_getitem__(cls,_):return cls
    @property
    def available(self):return self.coordinator.last_update_success

class FakeRegistry:
    def __init__(self):self.rows={};self.updates=[]
    def async_get_entity_id(self,domain,platform,unique):
        return next((row.entity_id for row in self.rows.values()
                    if row.entity_id.startswith(domain+".") and row.platform==platform and row.unique_id==unique),None)
    def async_get(self,id):return self.rows.get(id)
    def async_update_entity(self,id,**changes):
        self.updates.append((id,changes))
        self.rows[id].__dict__.update(changes)

def module(name,**kw):
    m=types.ModuleType(name);m.__dict__.update(kw);return m

def entry(key,mode="ON"):
    e=types.SimpleNamespace(entry_id=key,unique_id="synthetic-"+key,data={"host":"192.168.10.1"})
    e.runtime_data=types.SimpleNamespace(config_entry=e,data={"network":{"bridge_mode":mode}},last_update_success=True)
    return e

def row(e,hidden,device=None,disabled=None,entity_id="sensor.bridge_mod",config_entry_id=None):
    return types.SimpleNamespace(entity_id=entity_id,unique_id=e.unique_id+"_network_bridge_mode",
                                 platform=DOMAIN,config_entry_id=config_entry_id or e.entry_id,
                                 hidden_by=hidden,device_id=device,disabled_by=disabled,name="Custom name")

class TestBridgeRegistry(unittest.TestCase):
    def setUp(self):
        self.registry=FakeRegistry()
        mod=module(PKG,Fast3896ConfigEntry=object);mod.__path__=[str(ROOT)]
        ns=types.SimpleNamespace
        modules={
            PKG:mod,
            PKG+".coordinator":module(PKG+".coordinator",Fast3896Coordinator=object),
            "homeassistant":module("homeassistant"),
            "homeassistant.components":module("homeassistant.components"),
            "homeassistant.components.sensor":module("homeassistant.components.sensor",SensorDeviceClass=ns(DATA_SIZE="size",TIMESTAMP="time"),SensorEntity=type("SensorEntity",(),{}),SensorEntityDescription=Description,SensorStateClass=ns(MEASUREMENT="measurement",TOTAL_INCREASING="total")),
            "homeassistant.const":module("homeassistant.const",PERCENTAGE="%",EntityCategory=ns(DIAGNOSTIC="diagnostic"),UnitOfInformation=ns(BYTES="B",GIGABYTES="GB"),CONF_HOST="host",Platform=ns(BINARY_SENSOR="binary_sensor",SENSOR="sensor",SELECT="select",SWITCH="switch",BUTTON="button")),
            "homeassistant.core":module("homeassistant.core",HomeAssistant=object),
            "homeassistant.helpers":module("homeassistant.helpers",entity_registry=ns(async_get=lambda hass:hass.registry,RegistryEntryHider=Hider)),
            "homeassistant.helpers.entity_platform":module("homeassistant.helpers.entity_platform",AddConfigEntryEntitiesCallback=object),
            "homeassistant.helpers.device_registry":module("homeassistant.helpers.device_registry",DeviceInfo=dict),
            "homeassistant.helpers.entity":module("homeassistant.helpers.entity",EntityDescription=Description),
            "homeassistant.helpers.update_coordinator":module("homeassistant.helpers.update_coordinator",CoordinatorEntity=CoordEntity),
        }
        self.modules=patch.dict(sys.modules,modules);self.modules.start()
        self.sensor=importlib.import_module(PKG+".sensor")
        self.addCleanup(self.modules.stop)

    def setup(self,e):
        created=[]
        def add(entities):
            for ent in entities:
                if ent.entity_description.key!="network_bridge_mode":continue
                created.append(ent)
                # Model HA entity_platform's normal device_info/async_get_or_create
                # behavior. It uses existing unique ID, current device_info and
                # applies visible_default only when creating a registry entry.
                reg=self.registry
                ident=ent._attr_unique_id
                id=reg.async_get_entity_id("sensor",DOMAIN,ident)
                device=ent._attr_device_info["identifiers"]
                self.assertEqual(device,{(DOMAIN,e.unique_id)})
                if id is None:
                    id="sensor.synthetic_bridge_"+e.entry_id
                    reg.rows[id]=row(e,None if ent.entity_description.entity_registry_visible_default else Hider.INTEGRATION,entity_id=id)
                # Real HA should resolve ownership by device registry. Do not
                # emulate modifications to a foreign config entry.
                if reg.rows[id].config_entry_id==e.entry_id:
                    reg.rows[id].device_id=next(iter(device))[1]
        asyncio.run(self.sensor.async_setup_entry(types.SimpleNamespace(registry=self.registry),e,add))
        self.assertEqual(len(created),1)
        return created[0]

    def test_new_visible_and_normalized_bridge_value(self):
        e=entry("new")
        sensor=self.setup(e)
        self.assertTrue(sensor.entity_description.entity_registry_visible_default)
        self.assertTrue(sensor._attr_has_entity_name)
        self.assertEqual(sensor._attr_unique_id,e.unique_id+"_network_bridge_mode")
        self.assertEqual(sensor.native_value,"ON")
        self.assertEqual(self.registry.updates,[])
        actual=self.registry.rows["sensor.synthetic_bridge_new"]
        self.assertIsNone(actual.hidden_by)
        self.assertEqual(actual.device_id,e.unique_id)
        e.runtime_data.data["network"]["bridge_mode"]=None
        self.assertFalse(sensor.available)
        e.runtime_data.data["network"]["bridge_mode"]="OFF"
        self.assertTrue(sensor.available)
        self.assertEqual(sensor.native_value,"OFF")

    def test_legacy_repaired_same_id_and_name_idempotent(self):
        e=entry("a")
        old=row(e,Hider.INTEGRATION)
        self.registry.rows[old.entity_id]=old
        self.setup(e)
        self.assertEqual(self.registry.updates,[(old.entity_id,{"hidden_by":None})])
        self.assertEqual(old.entity_id,"sensor.bridge_mod")
        self.assertEqual(old.name,"Custom name")
        self.assertEqual(old.unique_id,e.unique_id+"_network_bridge_mode")
        self.assertEqual(old.device_id,e.unique_id)
        self.assertIsNone(old.hidden_by)
        self.setup(e)
        self.assertEqual(len(self.registry.updates),1)
        self.assertEqual(len(self.registry.rows),1)

    def test_user_flags_and_other_entry_untouched(self):
        e=entry("a")
        own=row(e,Hider.USER,disabled="user")
        other=row(entry("b"),Hider.INTEGRATION,entity_id="sensor.other_bridge")
        self.registry.rows={own.entity_id:own,other.entity_id:other}
        self.setup(e)
        self.assertEqual(self.registry.updates,[])
        self.assertEqual(own.hidden_by,Hider.USER)
        self.assertEqual(own.disabled_by,"user")
        self.assertEqual(other.hidden_by,Hider.INTEGRATION)
        self.assertIsNone(other.device_id)

    def test_foreign_entry_collision_not_migrated(self):
        e=entry("a")
        foreign=row(e,Hider.INTEGRATION,config_entry_id="foreign")
        self.registry.rows[foreign.entity_id]=foreign
        self.setup(e)
        self.assertEqual(self.registry.updates,[])
        self.assertEqual(foreign.hidden_by,Hider.INTEGRATION)
        self.assertIsNone(foreign.device_id)
