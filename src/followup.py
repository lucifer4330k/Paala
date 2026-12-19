"""8 AM: ask last night's alerted farmers whether frost hit, and learn each place's forecast bias."""
import datetime
import time
import traceback
from decimal import Decimal

from boto3.dynamodb.conditions import Attr

import db
import telegram as tg
from weather import last_night_min

ASK = {"hi": ("कल रात खेत में पाला पड़ा क्या?", "हाँ, पड़ा", "नहीं"),
       "en": ("Did frost hit your field last night?", "Yes", "No"),
       "pa": ("ਕੀ ਕੱਲ੍ਹ ਰਾਤ ਖੇਤ ਵਿੱਚ ਕੋਰਾ ਪਿਆ?", "ਹਾਂ", "ਨਹੀਂ")}
ALPHA, MAX_BIAS = 0.3, 5.0  # bias moves 30% toward each night's error, capped at 5 C either way
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def handler(event, _ctx):
    return {"asked": ask_feedback(), "calibrated": calibrate()}


def ask_feedback():
    since = int(time.time()) - 20 * 3600
    alerts = db.scan_all(db.alerts, FilterExpression=Attr("ts").gte(since) & Attr("level").ne("none")
                         & Attr("feedback").not_exists())
    latest = {}
    for a in alerts:  # demo scans can leave several alerts per farmer: ask once
        if a["ts"] > latest.get(a["chat_id"], {"ts": 0})["ts"]:
            latest[a["chat_id"]] = a
    for chat_id, a in latest.items():
        q, yes, no = ASK.get(a.get("lang", "hi"), ASK["hi"])
        tg.send_message(chat_id, q, {"inline_keyboard": [[{"text": yes, "callback_data": f"fb:yes:{a['ts']}"},
                                                          {"text": no, "callback_data": f"fb:no:{a['ts']}"}]]})
    return len(latest)


def next_bias(bias, forecast, actual):
    return max(-MAX_BIAS, min(MAX_BIAS, (1 - ALPHA) * bias + ALPHA * (actual - forecast)))


def calibrate():
    yesterday = (datetime.datetime.now(IST) - datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    done = 0
    for c in db.scan_all(db.calibration, FilterExpression=Attr("fc_day").eq(yesterday)):
        try:
            lat, lon = (float(x) for x in c["loc"].split(","))
            actual = last_night_min(lat, lon)
            bias = next_bias(float(c.get("bias", 0)), float(c["fc_tmin"]), actual)
            db.update(db.calibration, {"loc": c["loc"]},
                      {"bias": Decimal(str(round(bias, 2))), "last_actual": Decimal(str(actual)),
                       "samples": int(c.get("samples", 0)) + 1, "fc_day": f"checked {yesterday}"})
            done += 1
        except Exception:
            traceback.print_exc()
    return done
