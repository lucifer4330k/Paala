import os

import requests


def _api(method):
    return f"https://api.telegram.org/bot{os.environ['TELEGRAM_TOKEN']}/{method}"


def call(method, **payload):
    r = requests.post(_api(method), json=payload, timeout=15)
    if not r.ok:
        print(f"telegram {method} failed: {r.status_code} {r.text[:300]}")
    return r


def send_message(chat_id, text, reply_markup=None):
    payload = {"chat_id": chat_id, "text": text}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return call("sendMessage", **payload)


def send_voice(chat_id, mp3, caption=""):
    data = {"chat_id": chat_id, "caption": caption}
    r = requests.post(_api("sendVoice"), data=data,
                      files={"voice": ("paala.mp3", mp3, "audio/mpeg")}, timeout=30)
    if not r.ok:  # some clients reject MP3 as a voice bubble; audio always works
        r = requests.post(_api("sendAudio"), data=data,
                          files={"audio": ("paala.mp3", mp3, "audio/mpeg")}, timeout=30)
    if not r.ok:
        print(f"telegram voice failed: {r.status_code} {r.text[:300]}")
    return r
