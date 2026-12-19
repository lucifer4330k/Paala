import os

import requests


def _api(method):
    return f"https://api.telegram.org/bot{os.environ['TELEGRAM_TOKEN']}/{method}"


def _post(method, **kw):
    # requests puts the full URL (with the bot token) in exception messages: never let them reach logs
    try:
        r = requests.post(_api(method), **kw)
    except requests.RequestException as e:
        print(f"telegram {method} failed: {type(e).__name__}")
        return None
    if not r.ok:
        print(f"telegram {method} failed: {r.status_code} {r.text[:300]}")
    return r


def call(method, **payload):
    return _post(method, json=payload, timeout=15)


def send_message(chat_id, text, reply_markup=None):
    payload = {"chat_id": chat_id, "text": text}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return call("sendMessage", **payload)


def download(file_id):
    r = call("getFile", file_id=file_id)
    if r is None or not r.ok:
        return None
    path = r.json()["result"]["file_path"]
    try:  # same rule as _post: the file URL holds the token
        f = requests.get(f"https://api.telegram.org/file/bot{os.environ['TELEGRAM_TOKEN']}/{path}", timeout=30)
    except requests.RequestException as e:
        print(f"telegram download failed: {type(e).__name__}")
        return None
    return f.content if f.ok else None


def send_voice(chat_id, mp3, caption=""):
    data = {"chat_id": chat_id, "caption": caption}
    r = _post("sendVoice", data=data, files={"voice": ("paala.mp3", mp3, "audio/mpeg")}, timeout=30)
    if r is None or not r.ok:  # some clients reject MP3 as a voice bubble; audio always works
        r = _post("sendAudio", data=data, files={"audio": ("paala.mp3", mp3, "audio/mpeg")}, timeout=30)
    return r
