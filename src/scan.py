"""Evening frost scan: forecast -> risk -> Hindi advisory -> Polly voice -> Telegram."""
import json
import os
import time
import traceback
import uuid
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Attr

import db
import telegram as tg
from advisory import make_advisory, to_voice
from weather import frost_risk, night_forecast

s3 = boto3.client("s3")
ADVICE = json.load(open(os.path.join(os.path.dirname(__file__), "crop_advice.json"), encoding="utf-8"))
ICON = {"none": "🟢", "moderate": "🟡", "high": "🟠", "severe": "🔴"}
LEVEL_HI = {"none": "कोई खतरा नहीं", "moderate": "मध्यम", "high": "ज़्यादा", "severe": "बहुत ज़्यादा"}


def handler(event, _ctx):
    force = bool((event or {}).get("force"))  # demo button: send even on a safe night
    farmers = db.scan_all(db.farmers, FilterExpression=Attr("step").eq("done"))
    cache, sent = {}, 0
    # shortcut: sequential loop fits a few hundred farmers in 300 s; fan out via SQS beyond that
    for f in farmers:
        try:
            key = (round(float(f["lat"]), 2), round(float(f["lon"]), 2))
            if key not in cache:
                cache[key] = frost_risk(night_forecast(*key))
            risk = cache[key]
            if risk["level"] == "none" and not force:
                continue
            alert(f, risk, key)
            sent += 1
        except Exception:
            traceback.print_exc()  # one bad farmer must not block everyone else's alert
    print(json.dumps({"farmers": len(farmers), "sent": sent, "force": force}))
    return {"farmers": len(farmers), "sent": sent}


def alert(f, risk, key):
    lang, crop, chat_id = f.get("lang", "hi"), f.get("crop", "default"), f["chat_id"]
    remedies = ADVICE.get(crop, ADVICE["default"])
    text = make_advisory(f.get("name", "Kisan"), crop, risk, remedies, lang)
    mp3 = to_voice(text, lang)

    ts = int(time.time())
    audio_key = f"alerts/{uuid.uuid4().hex}.mp3"  # opaque: the key ends up in public presigned URLs
    s3.put_object(Bucket=os.environ["AUDIO_BUCKET"], Key=audio_key, Body=mp3, ContentType="audio/mpeg")

    level = LEVEL_HI[risk["level"]] if lang == "hi" else risk["level"]
    header = (f"{ICON[risk['level']]} {'पाला खतरा' if lang == 'hi' else 'Frost risk'}: {level}\n"
              f"🌡️ {'न्यूनतम' if lang == 'hi' else 'Min'} {risk['tmin']}°C @ {risk['coldest_at']}"
              f" · {'मिट्टी' if lang == 'hi' else 'soil'} {risk['soil_min']}°C")
    tg.send_voice(chat_id, mp3, caption=header)
    tg.send_message(chat_id, f"{header}\n\n{text}")

    db.alerts.put_item(Item={
        "chat_id": chat_id, "ts": ts, "name": f.get("name", ""), "crop": crop,
        "level": risk["level"], "tmin": Decimal(str(risk["tmin"])), "coldest_at": risk["coldest_at"],
        "lat": Decimal(str(key[0])), "lon": Decimal(str(key[1])), "text": text, "audio_key": audio_key})
