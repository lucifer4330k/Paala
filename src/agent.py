import os

from strands import Agent, tool
from strands.models import BedrockModel

import db
from advice import adjust, remedies, stage
from advisory import lang_name
from weather import frost_risk, hazards, night_forecast, week_forecast


@tool
def protection_steps(topic: str) -> list:
    """Proven protection steps. topic: a crop (sarson, aloo, chana, gehun, sabzi), 'livestock' or 'fog'."""
    return remedies(topic.lower())


def build_agent(farmer):
    key = db.loc_key(farmer)  # tools are bound to the farmer's field so the model can't pass wrong coords
    crop_stage = stage(farmer.get("crop"), farmer.get("sown_ts"))

    @tool
    def tonight_weather() -> dict:
        """Tonight at this farmer's field: frost risk level, min air and soil temp, coldest hour,
        whether the crop is flowering, dense fog at dawn, and cold wave."""
        n, b = night_forecast(*key), db.bias_for(key)
        return {**adjust(frost_risk(n, b), crop_stage), **hazards(n, b), "crop_stage": crop_stage}

    @tool
    def week_outlook() -> list:
        """Frost risk for each of the next 7 nights at this farmer's field (first entry is tonight)."""
        b = db.bias_for(key)
        return [{"night_of": n["time"][0][:10], **frost_risk(n, b)} for n in week_forecast(*key)]

    return Agent(
        model=BedrockModel(model_id=os.environ.get("MODEL_ID", "us.amazon.nova-lite-v1:0"),
                           region_name=os.environ.get("AI_REGION", "us-east-1")),
        tools=[tonight_weather, week_outlook, protection_steps],
        callback_handler=None,
        system_prompt=(f"You are Paala, a frost and winter-weather advisor for {farmer.get('name', 'a farmer')}, "
                       f"who grows {farmer.get('crop', 'rabi crops')}"
                       + (" and keeps animals" if farmer.get("livestock") else "") + ". "
                       "Answer in the language and script the farmer writes in; if unclear, use "
                       f"{lang_name(farmer.get('lang', 'hi'))}. Use 2-4 short sentences, plain text, no markdown. "
                       "Always call tonight_weather or week_outlook before saying anything about weather, and "
                       "quote the minimum temperature. Use protection_steps for what to do."))


def ask(farmer, text):
    return str(build_agent(farmer)(text)).strip()
