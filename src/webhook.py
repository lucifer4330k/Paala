"""Telegram webhook: onboarding (/start -> language -> location -> crop) and Q&A."""
import base64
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

T = {
    "hi": {
        "loc": "📍 नीचे बटन दबाकर अपने खेत की लोकेशन भेजें (खेत पर खड़े होकर भेजें तो सबसे अच्छा)।",
        "loc_btn": "📍 लोकेशन भेजें",
        "crop": "आपकी मुख्य फसल कौन सी है?",
        "done": "✅ हो गया! मैं रोज़ शाम 5 बजे आपके खेत का मौसम देखूंगा। पाला पड़ने का खतरा हुआ तो "
                "आवाज़ में संदेश भेजूंगा। आप कभी भी सवाल पूछ सकते हैं, जैसे: \"आज रात सरसों को पानी दूं?\"",
        "finish": "पहले रजिस्ट्रेशन पूरा करें। दोबारा शुरू करने के लिए /start दबाएं।",
    },
    "en": {
        "loc": "📍 Tap the button below to share your field's location (best sent from the field).",
        "loc_btn": "📍 Share location",
        "crop": "What is your main crop?",
        "done": "✅ Done! I'll check your field's weather every evening at 5 PM and send a voice "
                "alert if frost is likely. Ask me anything, e.g. \"Should I irrigate tonight?\"",
        "finish": "Please finish registering first. Send /start to begin again.",
    },
}

MAX_QUESTION = 500  # cap model input from untrusted users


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
        db.farmers.put_item(Item={"chat_id": chat_id, "step": "lang", "created": int(time.time()),
                                  "name": (msg.get("from") or {}).get("first_name", "Kisan")[:40]})
        tg.send_message(chat_id, "🌾 नमस्ते! मैं पाला हूँ — आपका पाला (frost) अलर्ट साथी।\n"
                                 "भाषा चुनें / Choose language:",
                        {"inline_keyboard": [[{"text": "हिंदी", "callback_data": "lang:hi"},
                                              {"text": "English", "callback_data": "lang:en"}]]})
        return

    farmer = db.farmers.get_item(Key={"chat_id": chat_id}).get("Item")
    if not farmer:
        tg.send_message(chat_id, "नमस्ते! शुरू करने के लिए /start दबाएं। Send /start to begin.")
        return
    lang = farmer.get("lang", "hi")

    if "location" in msg and farmer.get("step") == "location":
        loc = msg["location"]
        db.farmers.update_item(
            Key={"chat_id": chat_id},
            UpdateExpression="SET lat = :a, lon = :o, step = :s",
            ExpressionAttributeValues={":a": Decimal(str(loc["latitude"])),
                                       ":o": Decimal(str(loc["longitude"])), ":s": "crop"})
        names = list(CROPS.items())
        rows = [[{"text": label, "callback_data": f"crop:{key}"} for key, label in names[i:i + 2]]
                for i in range(0, len(names), 2)]
        tg.send_message(chat_id, "👍", {"remove_keyboard": True})
        tg.send_message(chat_id, T[lang]["crop"], {"inline_keyboard": rows})
        return

    if text and farmer.get("step") == "done":
        tg.call("sendChatAction", chat_id=chat_id, action="typing")
        from agent import ask  # lazy: keeps onboarding cold starts fast
        tg.send_message(chat_id, ask(farmer, text[:MAX_QUESTION]))
    elif text:
        tg.send_message(chat_id, T[lang]["finish"])


def on_button(cq):
    tg.call("answerCallbackQuery", callback_query_id=cq["id"])
    chat_id = str(cq["message"]["chat"]["id"])
    kind, _, val = (cq.get("data") or "").partition(":")

    if kind == "lang" and val in T:
        db.farmers.update_item(Key={"chat_id": chat_id},
                               UpdateExpression="SET lang = :l, step = :s",
                               ExpressionAttributeValues={":l": val, ":s": "location"})
        tg.send_message(chat_id, T[val]["loc"],
                        {"keyboard": [[{"text": T[val]["loc_btn"], "request_location": True}]],
                         "resize_keyboard": True, "one_time_keyboard": True})
    elif kind == "crop" and val in CROPS:
        # only from the crop step: an old crop button must not mark a farmer "done" without a location
        try:
            farmer = db.farmers.update_item(Key={"chat_id": chat_id},
                                            UpdateExpression="SET crop = :c, step = :s",
                                            ConditionExpression="step = :want AND attribute_exists(lat)",
                                            ExpressionAttributeValues={":c": val, ":s": "done", ":want": "crop"},
                                            ReturnValues="ALL_NEW")["Attributes"]
        except db.farmers.meta.client.exceptions.ConditionalCheckFailedException:
            tg.send_message(chat_id, "Send /start to register again. रजिस्टर करने के लिए /start दबाएं।")
            return
        tg.send_message(chat_id, T[farmer.get("lang", "hi")]["done"])
