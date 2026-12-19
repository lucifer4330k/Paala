import json
import urllib.request

HOURLY = "temperature_2m,soil_temperature_0cm,wind_speed_10m,cloud_cover,visibility"


def hourly(lat, lon, days=2, past_days=0):
    url = ("https://api.open-meteo.com/v1/forecast"
           f"?latitude={lat}&longitude={lon}&hourly={HOURLY}"
           f"&timezone=Asia%2FKolkata&forecast_days={days}&past_days={past_days}")
    return json.load(urllib.request.urlopen(url, timeout=10))["hourly"]


def night(h, d=0):
    """6 PM on day d -> 8 AM next day. Hourly data starts at local midnight of its first day."""
    idx = range(18 + 24 * d, 33 + 24 * d)
    return {k: [h[k][i] for i in idx] for k in h}


def night_forecast(lat, lon):
    return night(hourly(lat, lon))


def week_forecast(lat, lon):
    h = hourly(lat, lon, days=8)
    return [night(h, d) for d in range(7)]


def last_night_min(lat, lon):
    """Last night's minimum. Past hours from Open-Meteo come from model analysis, not the old forecast."""
    n = night(hourly(lat, lon, days=1, past_days=1))
    return min(n["temperature_2m"][:14])  # up to 7 AM; the 8 AM hour may still be forecast at run time


def frost_risk(n, bias=0.0):
    """bias = learned (actual - forecast) for this place; added before scoring."""
    t = [x + bias for x in n["temperature_2m"]]
    s = [x + bias for x in n["soil_temperature_0cm"]]
    tmin, smin = min(t), min(s)
    calm = sum(n["wind_speed_10m"]) / len(t) < 7    # km/h
    clear = sum(n["cloud_cover"]) / len(t) < 30     # %
    score = 3 if (tmin <= 0 or smin <= 0) else 2 if tmin <= 2 else 1 if tmin <= 4 else 0
    if score and calm and clear:                     # clear, calm nights lose heat fastest
        score = min(3, score + 1)
    coldest = n["time"][t.index(tmin)][-5:]
    return {"level": ["none", "moderate", "high", "severe"][score],
            "tmin": round(tmin, 1), "soil_min": round(smin, 1), "coldest_at": coldest,
            "calm": calm, "clear": clear}


def hazards(n, bias=0.0):
    """Cold wave for livestock (IMD plains criterion: min <= 4 C) and dense fog at dawn (visibility < 200 m)."""
    tmin = min(n["temperature_2m"]) + bias
    dawn = [(v, n["time"][i][-5:]) for i, v in enumerate(n.get("visibility") or [])
            if 10 <= i <= 14 and v is not None]   # 4 AM - 8 AM, when produce goes to the mandi
    vis, at = min(dawn) if dawn else (None, None)
    return {"cold_wave": tmin <= 4, "fog": vis is not None and vis < 200,
            "visibility_m": None if vis is None else round(vis), "fog_at": at}
