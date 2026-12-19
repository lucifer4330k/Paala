import json
import os

from strands import Agent, tool
from strands.models import BedrockModel

from weather import frost_risk, night_forecast

ADVICE = json.load(open(os.path.join(os.path.dirname(__file__), "crop_advice.json"), encoding="utf-8"))


@tool
def crop_protection(crop: str) -> list:
    """Proven frost-protection steps for a crop (sarson, aloo, chana, gehun, sabzi)."""
    return ADVICE.get(crop.lower(), ADVICE["default"])


def build_agent(farmer):
    lat, lon = float(farmer["lat"]), float(farmer["lon"])

    @tool
    def tonight_frost() -> dict:
        """Frost risk tonight at this farmer's field: min air temp, min soil temp, coldest hour, risk level."""
        return frost_risk(night_forecast(lat, lon))  # bound to the farmer's field so the model can't pass wrong coords

    return Agent(
        model=BedrockModel(model_id=os.environ.get("MODEL_ID", "us.amazon.nova-lite-v1:0"),
                           region_name=os.environ.get("AI_REGION", "us-east-1")),
        tools=[tonight_frost, crop_protection],
        callback_handler=None,
        system_prompt=(f"You are Paala, a frost advisor for {farmer.get('name', 'a farmer')}, who grows "
                       f"{farmer.get('crop', 'rabi crops')}. Answer in the user's language "
                       "(Hindi/Hinglish/English), in 2-4 short sentences, plain text with no markdown. "
                       "Always call tonight_frost before saying anything about weather, and quote "
                       "tonight's minimum temperature. Use crop_protection for what to do."))


def ask(farmer, text):
    return str(build_agent(farmer)(text)).strip()
