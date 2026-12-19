"""Telegram webhook: onboarding (/start -> language -> location -> crop -> sowing -> livestock),
typed and voice questions, frost feedback buttons, and the village leader list."""
import base64
import datetime
import hmac
import json
import os
import time
import traceback
from decimal import Decimal

import db
import telegram as tg

CROPS = {"sarson": "सरसों Sarson", "aloo": "आलू Aloo", "chana": "चना Chana",
         "gehun": "गेहूं Gehun", "sabzi": "सब्ज़ी Sabzi"}
LANG_BUTTONS = [[("हिंदी", "hi"), ("English", "en")], [("ਪੰਜਾਬੀ", "pa"), ("राजस्थानी", "raj")], [("भोजपुरी", "bho")]]
SOWN_DAYS = ["15", "45", "75", "105"]  # midpoints of the four "when did you sow" buttons

T = {
    "hi": {
        "loc": "📍 नीचे बटन दबाकर अपने खेत की लोकेशन भेजें (खेत पर खड़े होकर भेजें तो सबसे अच्छा)।",
        "loc_btn": "📍 लोकेशन भेजें",
        "crop": "आपकी मुख्य फसल कौन सी है?",
        "sown": "बुवाई कब की थी?",
        "sown_opts": ["1 महीने से कम", "1-2 महीने", "2-3 महीने", "3 महीने से ज़्यादा"],
        "stock": "क्या आपके पास पशु हैं? (शीत लहर में उनके लिए भी सलाह भेजूंगा)",
        "yes": "हाँ", "no": "नहीं",
        "done": "✅ हो गया! मैं रोज़ शाम 5 बजे आपके खेत का मौसम देखूंगा। पाला या घने कोहरे का खतरा हुआ तो "
                "आवाज़ में संदेश भेजूंगा, और हर रविवार हफ़्ते का हाल। आप लिखकर या बोलकर सवाल पूछ सकते हैं, "
                "जैसे: \"आज रात सरसों को पानी दूं?\" गाँव के लोगों की सूची के लिए /village भेजें।",
        "finish": "पहले रजिस्ट्रेशन पूरा करें। दोबारा शुरू करने के लिए /start दबाएं।",
        "listening": "🎧 सुन रहा हूँ...",
        "too_long": "कृपया 1 मिनट से छोटा संदेश भेजें।",
        "thanks": "🙏 धन्यवाद! इससे हमारा अनुमान और सटीक होता है।",
        "quota": "आज के सवालों की सीमा पूरी हो गई। कल फिर पूछें। शाम का पाला अलर्ट रोज़ की तरह आएगा।",
    },
    "en": {
        "loc": "📍 Tap the button below to share your field's location (best sent from the field).",
        "loc_btn": "📍 Share location",
        "crop": "What is your main crop?",
        "sown": "When did you sow?",
        "sown_opts": ["Under 1 month", "1-2 months", "2-3 months", "Over 3 months"],
        "stock": "Do you keep animals? (I'll add advice for them on cold wave nights)",
        "yes": "Yes", "no": "No",
        "done": "✅ Done! I'll check your field every evening at 5 PM and send a voice alert if frost or "
                "dense fog is likely, plus a weekly outlook every Sunday. Ask me anything by text or voice, "
                "e.g. \"Should I irrigate tonight?\" Send /village to keep a list of farmers to warn.",
        "finish": "Please finish registering first. Send /start to begin again.",
        "listening": "🎧 Listening...",
        "too_long": "Please send a voice message shorter than 1 minute.",
        "thanks": "🙏 Thank you! This makes our forecast more accurate.",
        "quota": "You've reached today's question limit. Ask again tomorrow; your evening frost alert still comes.",
    },
    "pa": {
        "loc": "📍 ਹੇਠਾਂ ਬਟਨ ਦਬਾ ਕੇ ਆਪਣੇ ਖੇਤ ਦੀ ਲੋਕੇਸ਼ਨ ਭੇਜੋ।",
        "loc_btn": "📍 ਲੋਕੇਸ਼ਨ ਭੇਜੋ",
        "crop": "ਤੁਹਾਡੀ ਮੁੱਖ ਫ਼ਸਲ ਕਿਹੜੀ ਹੈ?",
        "sown": "ਬਿਜਾਈ ਕਦੋਂ ਕੀਤੀ ਸੀ?",
        "sown_opts": ["1 ਮਹੀਨੇ ਤੋਂ ਘੱਟ", "1-2 ਮਹੀਨੇ", "2-3 ਮਹੀਨੇ", "3 ਮਹੀਨੇ ਤੋਂ ਵੱਧ"],
        "stock": "ਕੀ ਤੁਹਾਡੇ ਕੋਲ ਪਸ਼ੂ ਹਨ? (ਸੀਤ ਲਹਿਰ ਵਿੱਚ ਉਹਨਾਂ ਲਈ ਵੀ ਸਲਾਹ ਭੇਜਾਂਗਾ)",
        "yes": "ਹਾਂ", "no": "ਨਹੀਂ",
        "done": "✅ ਹੋ ਗਿਆ! ਮੈਂ ਹਰ ਸ਼ਾਮ 5 ਵਜੇ ਤੁਹਾਡੇ ਖੇਤ ਦਾ ਮੌਸਮ ਦੇਖਾਂਗਾ ਅਤੇ ਕੋਰੇ ਜਾਂ ਸੰਘਣੀ ਧੁੰਦ ਦਾ ਖ਼ਤਰਾ ਹੋਣ "
                "'ਤੇ ਆਵਾਜ਼ ਵਿੱਚ ਸੁਨੇਹਾ ਭੇਜਾਂਗਾ, ਨਾਲ ਹਰ ਐਤਵਾਰ ਹਫ਼ਤੇ ਦਾ ਹਾਲ। ਤੁਸੀਂ ਲਿਖ ਕੇ ਜਾਂ ਬੋਲ ਕੇ ਸਵਾਲ ਪੁੱਛ "
                "ਸਕਦੇ ਹੋ। ਪਿੰਡ ਦੀ ਸੂਚੀ ਲਈ /village ਭੇਜੋ।",
        "finish": "ਪਹਿਲਾਂ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਪੂਰੀ ਕਰੋ। ਦੁਬਾਰਾ ਸ਼ੁਰੂ ਕਰਨ ਲਈ /start ਦਬਾਓ।",
        "listening": "🎧 ਸੁਣ ਰਿਹਾ ਹਾਂ...",
        "too_long": "ਕਿਰਪਾ ਕਰਕੇ 1 ਮਿੰਟ ਤੋਂ ਛੋਟਾ ਸੁਨੇਹਾ ਭੇਜੋ।",
        "thanks": "🙏 ਧੰਨਵਾਦ! ਇਸ ਨਾਲ ਸਾਡਾ ਅਨੁਮਾਨ ਹੋਰ ਸਹੀ ਹੁੰਦਾ ਹੈ।",
        "quota": "ਅੱਜ ਦੇ ਸਵਾਲਾਂ ਦੀ ਹੱਦ ਪੂਰੀ ਹੋ ਗਈ। ਕੱਲ੍ਹ ਫਿਰ ਪੁੱਛੋ। ਸ਼ਾਮ ਦਾ ਕੋਰਾ ਅਲਰਟ ਆਮ ਵਾਂਗ ਆਵੇਗਾ।",
    },
}
# Rajasthani and Bhojpuri speakers read Hindi; their alerts and voice notes are in their own language.
LANGS = {code for row in LANG_BUTTONS for _, code in row}
RESTART = "Send /start to register again. रजिस्टर करने के लिए /start दबाएं।"
VILLAGE_HELP = ("👥 गाँव सूची / Village list\n"
                "/add नाम फसल — जोड़ें / add (e.g. /add Ramesh sarson)\n"
                "/remove 2 — हटाएं / remove\n"
                "पाला या कोहरे वाली शाम को मैं बताऊंगा किसे चेताना है। "
                "On risky evenings I'll send you who to warn.\n"
                "फसल / crops: sarson, aloo, chana, gehun, sabzi")
MAX_QUESTION = 500   # cap model input from untrusted users
MAX_MEMBERS = 200
MAX_VOICE_SECONDS = 60
DAILY_QUESTIONS = 20  # typed + voice, per farmer per day
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def t_for(lang):
    return T.get(lang, T["hi"])


def handler(event, _ctx):
    secret = os.environ.get("TELEGRAM_SECRET", "")
    given = (event.get("headers") or {}).get("x-telegram-bot-api-secret-token", "")
    if not secret or not hmac.compare_digest(given, secret):
        return {"statusCode": 403, "body": "forbidden"}
    body = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode()
    try:
        handle(json.loads(body))
    except Exception:
        traceback.print_exc()  # still 200: a non-2xx makes Telegram redeliver the same update forever
    return {"statusCode": 200, "body": "ok"}


def handle(update):
    if "callback_query" in update:
        return on_button(update["callback_query"])
    msg = update.get("message") or {}
    if "chat" not in msg:
        return
    chat_id = str(msg["chat"]["id"])
    text = (msg.get("text") or "").strip()

    if text.startswith("/start"):
        # update, not put: re-registering must keep the question quota and the village list
        db.update(db.farmers, {"chat_id": chat_id},
                  {"step": "lang", "created": int(time.time()),
                   "name": (msg.get("from") or {}).get("first_name", "Kisan")[:40]})
        tg.send_message(chat_id, "🌾 नमस्ते! मैं पाला हूँ — आपका पाला (frost) अलर्ट साथी।\n"
                                 "भाषा चुनें / Choose language:",
                        {"inline_keyboard": [[{"text": label, "callback_data": f"lang:{code}"}
                                              for label, code in row] for row in LANG_BUTTONS]})
        return

    farmer = db.farmers.get_item(Key={"chat_id": chat_id}).get("Item")
    if not farmer:
        tg.send_message(chat_id, "नमस्ते! शुरू करने के लिए /start दबाएं। Send /start to begin.")
        return
    t = t_for(farmer.get("lang", "hi"))
    done = farmer.get("step") == "done"

    if "location" in msg and farmer.get("step") == "location":
        loc = msg["location"]
        db.update(db.farmers, {"chat_id": chat_id},
                  {"lat": Decimal(str(loc["latitude"])), "lon": Decimal(str(loc["longitude"])), "step": "crop"})
        names = list(CROPS.items())
        tg.send_message(chat_id, "👍", {"remove_keyboard": True})
        tg.send_message(chat_id, t["crop"], buttons([(label, f"crop:{key}") for key, label in names]))
    elif done and text.split("@")[0].split(" ")[0] in ("/village", "/add", "/remove"):
        village(chat_id, farmer, text)
    elif done and "voice" in msg:
        if msg["voice"].get("duration", 0) > MAX_VOICE_SECONDS:
            tg.send_message(chat_id, t["too_long"])
        elif quota_ok(chat_id, t):
            invoke_voice({"chat_id": chat_id, "file_id": msg["voice"]["file_id"]})
            tg.send_message(chat_id, t["listening"])
    elif done and text:
        if not quota_ok(chat_id, t):
            return
        tg.call("sendChatAction", chat_id=chat_id, action="typing")
        from agent import ask  # lazy: keeps onboarding cold starts fast
        tg.send_message(chat_id, ask(farmer, text[:MAX_QUESTION]))
    elif text or "voice" in msg:
        tg.send_message(chat_id, t["finish"])


def quota_ok(chat_id, t):
    """Each question costs Bedrock (and Transcribe + Polly for voice), and anyone on Telegram can register."""
    today = datetime.datetime.now(IST).strftime("%Y-%m-%d")
    if db.take_quota(chat_id, today, DAILY_QUESTIONS):
        return True
    tg.send_message(chat_id, t["quota"])
    return False


def buttons(pairs, per_row=2):
    return {"inline_keyboard": [[{"text": label, "callback_data": data} for label, data in pairs[i:i + per_row]]
                                for i in range(0, len(pairs), per_row)]}


def invoke_voice(payload):
    import boto3  # transcription can take ~20 s, so it runs in its own Lambda; the webhook answers Telegram now
    boto3.client("lambda").invoke(FunctionName=os.environ["VOICE_FN"], InvocationType="Event",
                                  Payload=json.dumps(payload).encode())


def advance(chat_id, want, sets):
    """Move onboarding one step only from the expected step, so a stale button cannot skip one."""
    cond = "#step = :want" + ("" if want == "lang" else " AND attribute_exists(lat)")
    try:
        return db.update(db.farmers, {"chat_id": chat_id}, sets, condition=cond,
                         values={":want": want}, ReturnValues="ALL_NEW")["Attributes"]
    except db.ConditionFailed:
        tg.send_message(chat_id, RESTART)
        return None


def on_button(cq):
    tg.call("answerCallbackQuery", callback_query_id=cq["id"])
    chat_id = str(cq["message"]["chat"]["id"])
    kind, _, val = (cq.get("data") or "").partition(":")

    if kind == "lang" and val in LANGS:
        if advance(chat_id, "lang", {"lang": val, "step": "location"}):
            t = t_for(val)
            tg.send_message(chat_id, t["loc"], {"keyboard": [[{"text": t["loc_btn"], "request_location": True}]],
                                                "resize_keyboard": True, "one_time_keyboard": True})
    elif kind == "crop" and val in CROPS:
        f = advance(chat_id, "crop", {"crop": val, "step": "sown"})
        if f:
            t = t_for(f.get("lang"))
            tg.send_message(chat_id, t["sown"], buttons([(o, f"sown:{d}") for o, d in zip(t["sown_opts"], SOWN_DAYS)]))
    elif kind == "sown" and val in SOWN_DAYS:
        f = advance(chat_id, "sown", {"sown_ts": int(time.time()) - int(val) * 86400, "step": "stock"})
        if f:
            t = t_for(f.get("lang"))
            tg.send_message(chat_id, t["stock"], buttons([(t["yes"], "stock:yes"), (t["no"], "stock:no")]))
    elif kind == "stock" and val in ("yes", "no"):
        f = advance(chat_id, "stock", {"livestock": val == "yes", "step": "done"})
        if f:
            tg.send_message(chat_id, t_for(f.get("lang"))["done"])
    elif kind == "fb":
        answer, _, ts = val.partition(":")
        if answer in ("yes", "no") and ts.isdigit():
            try:
                db.update(db.alerts, {"chat_id": chat_id, "ts": int(ts)}, {"feedback": answer},
                          condition="attribute_exists(chat_id) AND attribute_not_exists(#feedback)")
            except db.ConditionFailed:
                return  # unknown alert or already answered
            farmer = db.farmers.get_item(Key={"chat_id": chat_id}).get("Item") or {}
            tg.send_message(chat_id, t_for(farmer.get("lang"))["thanks"])


def village(chat_id, farmer, text):
    """A village leader or KVK worker keeps a list of farmers without phones; members share the leader's location."""
    members = list(farmer.get("members", []))
    cmd, _, rest = text.partition(" ")
    cmd = cmd.split("@")[0]  # "/add@PaalaBot" in group chats
    words = rest.split()
    if cmd == "/add" and words and len(members) < MAX_MEMBERS:
        crop = words[-1].lower() if len(words) > 1 and words[-1].lower() in CROPS else "default"
        name = " ".join(words[:-1] if crop != "default" else words)[:40]
        members.append({"name": name, "crop": crop})
    elif cmd == "/remove" and rest.strip().isdigit() and 1 <= int(rest) <= len(members):
        members.pop(int(rest) - 1)
    if members != farmer.get("members", []):
        db.update(db.farmers, {"chat_id": chat_id}, {"members": members})
    listing = "\n".join(f"{i}. {m['name']} — {m['crop']}" for i, m in enumerate(members, 1)) or "—"
    tg.send_message(chat_id, f"{VILLAGE_HELP}\n\n{listing}")
