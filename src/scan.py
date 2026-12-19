"""Evening scan: forecast -> risk (with learned bias and crop stage) -> advisory -> Polly voice -> Telegram."""
import json
import os
import time
import traceback
import uuid
from decimal import Decimal
from urllib.parse import quote

import boto3
from boto3.dynamodb.conditions import Attr

import db
import telegram as tg
from advice import ICON, adjust, stage
from advisory import make_advisory, make_village_list, to_voice
from weather import frost_risk, hazards, night_forecast

s3 = boto3.client("s3")
LEVEL_LABEL = {
    "hi": ("पाला", {"none": "कोई खतरा नहीं", "moderate": "मध्यम", "high": "ज़्यादा", "severe": "बहुत ज़्यादा"}),
    "en": ("Frost", {"none": "no risk", "moderate": "moderate", "high": "high", "severe": "severe"}),
    "pa": ("ਕੋਰਾ", {"none": "ਕੋਈ ਖ਼ਤਰਾ ਨਹੀਂ", "moderate": "ਦਰਮਿਆਨਾ", "high": "ਜ਼ਿਆਦਾ", "severe": "ਬਹੁਤ ਜ਼ਿਆਦਾ"}),
}
SHARE = {"en": "📲 Share on WhatsApp", "pa": "📲 WhatsApp 'ਤੇ ਭੇਜੋ"}
MAX_LISTED = 40  # shortcut: one model call lists at most 40 villagers; chunk the list for bigger villages


def handler(event, _ctx):
    force = bool((event or {}).get("force"))  # demo button: send even on a safe night
    farmers = db.scan_all(db.farmers, FilterExpression=Attr("step").eq("done"))
    cache, sent = {}, 0
    # shortcut: sequential loop fits a few hundred farmers in 300 s; fan out via SQS beyond that
    for f in farmers:
        try:
            key = db.loc_key(f)
            if key not in cache:
                n, b = night_forecast(*key), db.bias_for(key)
                cache[key] = (frost_risk(n, b), hazards(n, b))
                record_forecast(key, n)
            place_risk, hz = cache[key]
            risk = adjust(place_risk, stage(f.get("crop"), f.get("sown_ts")))
            risky_place = place_risk["level"] != "none" or hz["fog"]
            if not (risk["level"] != "none" or hz["fog"] or (hz["cold_wave"] and f.get("livestock")) or force):
                continue
            alert(f, risk, hz, key)
            sent += 1
            if f.get("members") and (risky_place or force):
                village_list(f, place_risk, hz)
        except Exception:
            traceback.print_exc()  # one bad farmer must not block everyone else's alert
    print(json.dumps({"farmers": len(farmers), "sent": sent, "force": force}))
    return {"farmers": len(farmers), "sent": sent}


def record_forecast(key, n):
    """Raw (uncorrected) forecast min, so tomorrow morning can compare it with what happened."""
    db.update(db.calibration, {"loc": f"{key[0]},{key[1]}"},
              {"fc_tmin": Decimal(str(min(n["temperature_2m"]))), "fc_day": n["time"][0][:10]})


def header_for(risk, hz, lang, livestock):
    word, labels = LEVEL_LABEL.get(lang, LEVEL_LABEL["hi"])
    lines = [f"{ICON[risk['level']]} {word}: {labels[risk['level']]}" + (" 🌼" if risk.get("flowering") else ""),
             f"🌡️ {risk['tmin']}°C @ {risk['coldest_at']} · 🌱 {risk['soil_min']}°C"]
    if hz["fog"]:
        lines.append(f"🌫️ {hz['visibility_m']} m @ {hz['fog_at']}")
    if hz["cold_wave"] and livestock:
        lines.append("🐄 ❄️")
    return "\n".join(lines)


def share_button(header, text, lang):
    bot = os.environ.get("BOT_USERNAME", "")
    msg = f"{header}\n\n{text[:500]}" + (f"\n\nमुफ़्त पाला अलर्ट / Free frost alerts: https://t.me/{bot}" if bot else "")
    return {"inline_keyboard": [[{"text": SHARE.get(lang, "📲 WhatsApp पर भेजें"),
                                  "url": "https://wa.me/?text=" + quote(msg)}]]}


def alert(f, risk, hz, key):
    lang, crop, chat_id = f.get("lang", "hi"), f.get("crop", "default"), f["chat_id"]
    text = make_advisory(f, risk, hz, lang)
    mp3 = to_voice(text, lang)

    ts = int(time.time())
    audio_key = f"alerts/{uuid.uuid4().hex}.mp3"  # opaque: the key ends up in public presigned URLs
    s3.put_object(Bucket=os.environ["AUDIO_BUCKET"], Key=audio_key, Body=mp3, ContentType="audio/mpeg")

    header = header_for(risk, hz, lang, f.get("livestock"))
    tg.send_voice(chat_id, mp3, caption=header)
    tg.send_message(chat_id, f"{header}\n\n{text}", share_button(header, text, lang))

    db.alerts.put_item(Item={
        "chat_id": chat_id, "ts": ts, "name": f.get("name", ""), "crop": crop, "lang": lang,
        "level": risk["level"], "tmin": Decimal(str(risk["tmin"])), "coldest_at": risk["coldest_at"],
        "fog": hz["fog"], "lat": Decimal(str(key[0])), "lon": Decimal(str(key[1])),
        "text": text, "audio_key": audio_key})


def village_list(leader, risk, hz):
    members = leader["members"]
    text = make_village_list(leader, members[:MAX_LISTED], risk, hz, leader.get("lang", "hi"))
    more = f"\n(+{len(members) - MAX_LISTED})" if len(members) > MAX_LISTED else ""
    tg.send_message(leader["chat_id"], f"👥 {ICON[risk['level']]} {risk['tmin']}°C\n\n{text}{more}")
