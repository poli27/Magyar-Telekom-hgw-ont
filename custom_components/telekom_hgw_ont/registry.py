"""One domain; internal model families are intentionally not registered integrations."""
from __future__ import annotations

from importlib import import_module

DOMAIN = "telekom_hgw_ont"
CONF_MODEL = "modem_model"
MODELS = {
    "sagemcom_fast3896": "Sagemcom F@st 3896",
    "technicolor_fga2233": "Technicolor FGA2233",
    "kaon_cg3000": "KAON CG3000",
    "sagemcom_fast5670": "Sagemcom F@st 5670 MT",
    "kaon_cg3006": "KAON CG3006",
    "kaon_pg2380g": "KAON PG2380G Tuning Box",
    "kaon_pg2390g": "KAON PG2390G",
    "sagemcom_fast5655v2": "Sagemcom F@st 5655v2 AC",
    "vantiva_fga2235": "Vantiva FGA2235MAG",
}
SRP = ("technicolor_fga2233", "vantiva_fga2235")
HTTP = ("sagemcom_fast5670", "sagemcom_fast5655v2")
CABLE_KAON = ("kaon_cg3000", "kaon_cg3006")
OPTIONS = {
    "sagemcom_fast3896": "Fast3896OptionsFlow",
    "technicolor_fga2233": "OntOptionsFlow",
    "vantiva_fga2235": "OntOptionsFlow",
    "kaon_cg3000": "KaonOptionsFlow",
    "kaon_cg3006": "KaonOptionsFlow",
    "kaon_pg2380g": "KaonOptionsFlow",
    "kaon_pg2390g": "KaonOptionsFlow",
    "sagemcom_fast5670": "Sagem5670OptionsFlow",
    "sagemcom_fast5655v2": "Sagem5655v2OptionsFlow",
}


def adapter(model, module=None):
    if model not in MODELS:
        raise ValueError("Unsupported modem model")
    name = f"{__package__}.models.{model}"
    return import_module(name + ("." + module if module else ""))


def entry_model(entry):
    model = entry.data.get(CONF_MODEL)
    if model not in MODELS:
        raise ValueError("Unknown modem model")
    return model


def model_platforms(model):
    return adapter(model, "const").PLATFORMS


def load_runtime(model):
    selected=adapter(model)
    for platform in model_platforms(model):
        adapter(model,str(platform))
    adapter(model,"options")
    return selected


async def setup_platform(platform, hass, entry, async_add_entities):
    model = entry_model(entry)
    if platform not in model_platforms(model):
        raise ValueError("Unsupported platform for modem model")
    return await adapter(model, platform).async_setup_entry(hass, entry, async_add_entities)
