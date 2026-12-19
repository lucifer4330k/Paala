"""Crop remedies, crop stage and the stage adjustment of risk, from crop_advice.json."""
import json
import os
import time

ADVICE = json.load(open(os.path.join(os.path.dirname(__file__), "crop_advice.json"), encoding="utf-8"))
LEVELS = ["none", "moderate", "high", "severe"]
ICON = {"none": "🟢", "moderate": "🟡", "high": "🟠", "severe": "🔴"}


def remedies(topic):
    """Steps for a crop (sarson, aloo, chana, gehun, sabzi), or for 'livestock' / 'fog'."""
    return ADVICE.get(f"_{topic}") if topic in ("livestock", "fog") else ADVICE.get(topic, ADVICE["default"])


def stage(crop, sown_ts, now=None):
    window = ADVICE["_flowering_days_after_sowing"].get(crop)
    if not window or not sown_ts:
        return None
    days = ((now or time.time()) - float(sown_ts)) / 86400
    return "before flowering" if days < window[0] else "flowering" if days <= window[1] else "after flowering"


def adjust(risk, crop_stage):
    """Frost at flowering kills flowers and young pods, so the same night is one level more dangerous."""
    if crop_stage == "flowering" and risk["level"] in ("moderate", "high"):
        return {**risk, "level": LEVELS[LEVELS.index(risk["level"]) + 1], "flowering": True}
    return {**risk, "flowering": crop_stage == "flowering"}
