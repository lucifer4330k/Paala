import json
import urllib.request


def night_forecast(lat, lon):
    url = ("https://api.open-meteo.com/v1/forecast"
           f"?latitude={lat}&longitude={lon}"
           "&hourly=temperature_2m,soil_temperature_0cm,wind_speed_10m,cloud_cover"
           "&timezone=Asia%2FKolkata&forecast_days=2")
    h = json.load(urllib.request.urlopen(url, timeout=10))["hourly"]
    idx = range(18, 33)  # hourly starts at local midnight today, so 18..32 = 6 PM tonight -> 8 AM tomorrow
    night = {k: [h[k][i] for i in idx] for k in h if k != "time"}
    night["time"] = [h["time"][i] for i in idx]
    return night


def frost_risk(n):
    t, s = n["temperature_2m"], n["soil_temperature_0cm"]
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
