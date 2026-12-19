"""Sunday 6 PM: a short voice note saying which nights look risky this week."""
import datetime
import traceback

from boto3.dynamodb.conditions import Attr

import db
import telegram as tg
from advice import ICON, adjust, stage
from advisory import make_weekly, to_voice
from weather import frost_risk, week_forecast


def handler(event, _ctx):
    farmers = db.scan_all(db.farmers, FilterExpression=Attr("step").eq("done"))
    cache, sent = {}, 0
    for f in farmers:
        try:
            key = db.loc_key(f)
            if key not in cache:
                b = db.bias_for(key)
                cache[key] = [(n["time"][0][:10], frost_risk(n, b)) for n in week_forecast(*key)]
            crop_stage = stage(f.get("crop"), f.get("sown_ts"))
            nights = [(datetime.date.fromisoformat(d).strftime("%A"), adjust(r, crop_stage)["level"], r["tmin"])
                      for d, r in cache[key]]
            lang = f.get("lang", "hi")
            text = make_weekly(f, nights, lang)
            strip = " ".join(f"{day[:3]} {ICON[level]}" for day, level, _ in nights)
            tg.send_voice(f["chat_id"], to_voice(text, lang), caption=f"📅 {strip}")
            tg.send_message(f["chat_id"], f"📅 {strip}\n\n{text}")
            sent += 1
        except Exception:
            traceback.print_exc()
    return {"farmers": len(farmers), "sent": sent}
