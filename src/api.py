"""Dashboard API: GET /risk (live map data) and POST /scan-now (demo button)."""
import hmac
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

import boto3
from boto3.dynamodb.conditions import Attr

import db
from weather import frost_risk, hazards, night_forecast

s3 = boto3.client("s3")
lam = boto3.client("lambda")
_forecasts = {}  # point -> (time, risk); per warm Lambda, since /risk is public and Open-Meteo free tier is ~10k calls/day

# Reference villages across the frost belt so the map is never empty.
VILLAGES = [("Bathinda", 30.21, 74.95), ("Sri Ganganagar", 29.90, 73.88), ("Hisar", 29.15, 75.72),
            ("Ludhiana", 30.90, 75.85), ("Karnal", 29.69, 76.99), ("Meerut", 28.98, 77.71),
            ("Bharatpur", 27.22, 77.49), ("Agra", 27.18, 78.01), ("Gwalior", 26.22, 78.18),
            ("Kanpur", 26.45, 80.33), ("Alwar", 27.55, 76.60), ("Bikaner", 28.02, 73.31),
            ("Srinagar", 34.08, 74.80), ("Anantnag", 33.73, 75.15), ("Pulwama", 33.87, 74.90),
            ("Jammu", 32.73, 74.86), ("Kullu", 31.96, 77.11)]


def handler(event, _ctx):
    route = event.get("routeKey")
    if route == "GET /risk":
        return resp(200, risk_map())
    if route == "POST /scan-now":
        want = os.environ.get("DEMO_KEY", "")
        given = (event.get("headers") or {}).get("x-demo-key", "")
        if not want or not hmac.compare_digest(given, want):
            return resp(401, {"error": "wrong demo key"})
        # async: a scan can outlast API Gateway's 30 s limit
        lam.invoke(FunctionName=os.environ["SCAN_FN"], InvocationType="Event", Payload=b'{"force": true}')
        return resp(202, {"started": True})
    return resp(404, {"error": "not found"})


def _risk_at(point):
    hit = _forecasts.get(point)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    try:
        n, b = night_forecast(point[0], point[1]), db.bias_for(point)
        risk = {**frost_risk(n, b), **hazards(n, b), "bias": round(b, 1)}
    except Exception as e:
        return {"level": "unknown", "error": str(e)[:100]}  # not cached, so the next load retries
    _forecasts[point] = (time.time(), risk)
    return risk


def risk_map():
    farmers = db.scan_all(db.farmers, FilterExpression=Attr("step").eq("done"))
    # Farmers are shown at ~1 km precision with first name only: never expose exact field or chat id.
    fpts = [(round(float(f["lat"]), 2), round(float(f["lon"]), 2)) for f in farmers]
    vpts = [(lat, lon) for _, lat, lon in VILLAGES]
    with ThreadPoolExecutor(8) as ex:
        risks = list(ex.map(_risk_at, vpts + fpts))
    villages = [{"name": n, "lat": la, "lon": lo, **r} for (n, la, lo), r in zip(VILLAGES, risks)]
    farmer_pts = [{"name": f.get("name", "")[:20], "crop": f.get("crop"), "lat": p[0], "lon": p[1], **r}
                  for f, p, r in zip(farmers, fpts, risks[len(VILLAGES):])]

    # shortcut: full table scan of alerts; add a GSI on ts once there are thousands
    all_alerts = db.scan_all(db.alerts)
    alerts = sorted(all_alerts, key=lambda a: a["ts"], reverse=True)[:20]
    stats = {"frost_confirmed": sum(a.get("feedback") == "yes" for a in all_alerts),
             "no_frost_reported": sum(a.get("feedback") == "no" for a in all_alerts),
             "village_members": sum(len(f.get("members", [])) for f in farmers),
             "places_calibrated": sum(1 for c in db.scan_all(db.calibration) if c.get("samples"))}
    recent = [{"ts": int(a["ts"]), "name": a.get("name", "")[:20], "crop": a.get("crop"),
               "level": a.get("level"), "tmin": float(a.get("tmin", 0)), "coldest_at": a.get("coldest_at"),
               "text": a.get("text", ""), "fog": bool(a.get("fog")), "feedback": a.get("feedback"),
               "audio": s3.generate_presigned_url("get_object", ExpiresIn=3600,
                                                  Params={"Bucket": os.environ["AUDIO_BUCKET"],
                                                          "Key": a["audio_key"]})}
              for a in alerts]
    return {"generated": int(time.time()), "villages": villages, "farmers": farmer_pts, "alerts": recent,
            "stats": stats}


def resp(code, body):
    return {"statusCode": code, "headers": {"content-type": "application/json"},
            "body": json.dumps(body, default=float, ensure_ascii=False)}
