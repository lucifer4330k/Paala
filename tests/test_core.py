"""Run: python -m pytest tests  (no AWS needed; db/telegram are stubbed)."""
import json
import os
import sys
import time
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from advice import adjust, stage  # noqa: E402
from weather import frost_risk, hazards, night  # noqa: E402


def mk_night(temps, soil=None, wind=10, cloud=50, vis=None):
    n = len(temps)
    return {"temperature_2m": temps, "soil_temperature_0cm": soil or temps,
            "wind_speed_10m": [wind] * n, "cloud_cover": [cloud] * n,
            "visibility": vis or [10000] * n,
            "time": [f"2026-12-20T{18 + i:02d}:00" if 18 + i < 24 else f"2026-12-21T{i - 6:02d}:00"
                     for i in range(n)]}


def test_levels():
    assert frost_risk(mk_night([10, 8, 6, 5]))["level"] == "none"
    assert frost_risk(mk_night([8, 4, 5]))["level"] == "moderate"
    assert frost_risk(mk_night([8, 1.5, 5]))["level"] == "high"
    assert frost_risk(mk_night([3, -1, 2]))["level"] == "severe"


def test_soil_frost_counts_even_if_air_is_above_zero():
    assert frost_risk(mk_night([5, 3, 4], soil=[2, -0.5, 1]))["level"] == "severe"


def test_clear_calm_night_bumps_one_level():
    r = frost_risk(mk_night([8, 4, 5], wind=3, cloud=10))
    assert r["level"] == "high" and r["calm"] and r["clear"]


def test_coldest_hour():
    r = frost_risk(mk_night([8, 6, 3, 2.5, 4, 5, 6, 7, 3.3]))
    assert r["tmin"] == 2.5 and r["coldest_at"] == "21:00"


def test_learned_bias_shifts_risk():
    n = mk_night([8, 5, 6])
    assert frost_risk(n)["level"] == "none"
    assert frost_risk(n, bias=-1.5)["level"] == "moderate"  # this place runs 1.5 C colder than forecast


def test_night_slices_by_day():
    h = {"time": [f"t{i}" for i in range(72)], "temperature_2m": list(range(72))}
    assert night(h, 1)["temperature_2m"] == list(range(42, 57))


def test_fog_only_counts_at_dawn():
    vis = [10000] * 15
    vis[2] = 50                      # 8 PM fog: not a transport problem
    assert not hazards(mk_night([9] * 15, vis=vis))["fog"]
    vis[12] = 150                    # 6 AM
    hz = hazards(mk_night([9] * 15, vis=vis))
    assert hz["fog"] and hz["visibility_m"] == 150 and hz["fog_at"] == "06:00" and not hz["cold_wave"]
    assert hazards(mk_night([3] * 15))["cold_wave"]


def test_flowering_raises_risk():
    now = time.time()
    assert stage("sarson", now - 60 * 86400, now) == "flowering"
    assert stage("sarson", now - 20 * 86400, now) == "before flowering"
    assert stage("aloo", now - 60 * 86400, now) is None
    assert adjust({"level": "moderate"}, "flowering")["level"] == "high"
    assert adjust({"level": "severe"}, "flowering")["level"] == "severe"
    assert adjust({"level": "moderate"}, "before flowering")["level"] == "moderate"


def test_calibration_moves_toward_error_and_caps():
    sys.modules.setdefault("db", types.ModuleType("db"))
    sys.modules.setdefault("telegram", types.ModuleType("telegram"))
    from followup import next_bias
    assert round(next_bias(0, forecast=5, actual=3), 2) == -0.6
    assert next_bias(-4.9, forecast=10, actual=-20) == -5.0


# ---- webhook flows with in-memory stubs ----

class ConditionFailed(Exception):
    pass


class FakeTable:
    def __init__(self):
        self.rows = {}

    @staticmethod
    def k(key):
        return tuple(key.values()) if len(key) > 1 else next(iter(key.values()))

    def put_item(self, Item):
        self.rows[Item["chat_id"]] = dict(Item)

    def get_item(self, Key):
        row = self.rows.get(self.k(Key))
        return {"Item": row} if row else {}


def fake_update(table, key, sets, condition=None, values=None, **kw):
    existed = table.k(key) in table.rows
    row = table.rows.get(table.k(key), dict(key))
    for part in (condition or "").split(" AND "):
        ok = {"#step = :want": lambda: row.get("step") == (values or {}).get(":want"),
              "attribute_exists(lat)": lambda: "lat" in row,
              "attribute_exists(chat_id)": lambda: existed,
              "attribute_not_exists(#feedback)": lambda: "feedback" not in row,
              "": lambda: True}[part]()
        if not ok:
            raise ConditionFailed()
    row.update(sets)
    table.rows[table.k(key)] = row
    return {"Attributes": row}


def load_webhook():
    sent, invoked = [], []
    db = types.ModuleType("db")
    db.farmers, db.alerts = FakeTable(), FakeTable()
    db.update, db.ConditionFailed = fake_update, ConditionFailed

    def take_quota(chat_id, today, limit):  # same row fields as db.take_quota, so /start can't hide a reset
        row = db.farmers.rows.setdefault(chat_id, {"chat_id": chat_id})
        n = row.get("q_n", 0) if row.get("q_day") == today else 0
        if n >= limit:
            return False
        row.update(q_n=n + 1, q_day=today)
        return True
    db.take_quota = take_quota
    tg = types.ModuleType("telegram")
    tg.send_message = lambda chat_id, text, markup=None: sent.append((text, markup))
    tg.call = lambda *a, **k: None
    sys.modules["db"], sys.modules["telegram"] = db, tg
    sys.modules.pop("webhook", None)
    import webhook
    webhook.invoke_voice = invoked.append
    os.environ["TELEGRAM_SECRET"] = "s" * 16
    return webhook, db, sent, invoked


def event(update, secret="s" * 16):
    return {"headers": {"x-telegram-bot-api-secret-token": secret}, "body": json.dumps(update)}


def msg(chat, **kw):
    return event({"message": {"chat": chat, "from": {"first_name": "Ramesh"}, **kw}})


def tap(chat, data):
    return event({"callback_query": {"id": "1", "data": data, "message": {"chat": chat}}})


def register(webhook, chat, lang="hi"):
    for e in (msg(chat, text="/start"), tap(chat, f"lang:{lang}"),
              msg(chat, location={"latitude": 30.21, "longitude": 74.95}),
              tap(chat, "crop:sarson"), tap(chat, "sown:45"), tap(chat, "stock:yes")):
        webhook.handler(e, None)


def test_rejects_wrong_secret():
    webhook, _, sent, _ = load_webhook()
    assert webhook.handler(event({}, secret="nope"), None)["statusCode"] == 403
    assert not sent


def test_full_onboarding():
    webhook, db, sent, _ = load_webhook()
    register(webhook, {"id": 42})
    f = db.farmers.rows["42"]
    assert (f["name"], f["lang"], f["crop"], f["step"], f["livestock"], float(f["lat"])) == \
        ("Ramesh", "hi", "sarson", "done", True, 30.21)
    assert abs(time.time() - 45 * 86400 - f["sown_ts"]) < 5
    assert sent[-1][0].startswith("✅")


def test_punjabi_onboarding_uses_gurmukhi():
    webhook, db, sent, _ = load_webhook()
    register(webhook, {"id": 9}, lang="pa")
    assert db.farmers.rows["9"]["lang"] == "pa" and "ਹੋ ਗਿਆ" in sent[-1][0]


def test_stale_crop_button_cannot_skip_location():
    webhook, db, sent, _ = load_webhook()
    chat = {"id": 7}
    webhook.handler(msg(chat, text="/start"), None)
    webhook.handler(tap(chat, "crop:aloo"), None)
    assert db.farmers.rows["7"]["step"] == "lang" and "/start" in sent[-1][0]


def test_village_list_add_and_remove():
    webhook, db, sent, _ = load_webhook()
    chat = {"id": 5}
    register(webhook, chat)
    webhook.handler(msg(chat, text="/add Sita Devi aloo"), None)
    webhook.handler(msg(chat, text="/add Mohan"), None)
    assert db.farmers.rows["5"]["members"] == [{"name": "Sita Devi", "crop": "aloo"},
                                               {"name": "Mohan", "crop": "default"}]
    webhook.handler(msg(chat, text="/remove 1"), None)
    assert db.farmers.rows["5"]["members"] == [{"name": "Mohan", "crop": "default"}]
    assert "1. Mohan" in sent[-1][0]


def test_frost_feedback_recorded_once():
    webhook, db, sent, _ = load_webhook()
    chat = {"id": 3}
    register(webhook, chat)
    db.alerts.rows[("3", 1000)] = {"chat_id": "3", "ts": 1000}
    webhook.handler(tap(chat, "fb:yes:1000"), None)
    webhook.handler(tap(chat, "fb:no:1000"), None)
    assert db.alerts.rows[("3", 1000)]["feedback"] == "yes"
    webhook.handler(tap(chat, "fb:yes:999"), None)  # unknown alert: nothing created
    assert ("3", 999) not in db.alerts.rows


def test_voice_message_goes_to_voice_lambda():
    webhook, _, sent, invoked = load_webhook()
    chat = {"id": 8}
    register(webhook, chat)
    webhook.handler(msg(chat, voice={"file_id": "abc", "duration": 5}), None)
    webhook.handler(msg(chat, voice={"file_id": "long", "duration": 300}), None)
    assert invoked == [{"chat_id": "8", "file_id": "abc"}]
    assert "1 मिनट" in sent[-1][0]


def test_daily_question_quota():
    webhook, _, sent, invoked = load_webhook()
    chat = {"id": 4}
    register(webhook, chat)
    webhook.DAILY_QUESTIONS = 1
    webhook.handler(msg(chat, voice={"file_id": "first", "duration": 5}), None)
    webhook.handler(msg(chat, voice={"file_id": "second", "duration": 5}), None)
    assert invoked == [{"chat_id": "4", "file_id": "first"}]
    assert "सीमा" in sent[-1][0]


def test_restart_keeps_quota_and_village_list():
    webhook, db, sent, invoked = load_webhook()
    chat = {"id": 6}
    register(webhook, chat)
    webhook.DAILY_QUESTIONS = 1
    webhook.handler(msg(chat, text="/add Sita"), None)
    webhook.handler(msg(chat, voice={"file_id": "first", "duration": 5}), None)
    register(webhook, chat)  # /start again
    webhook.handler(msg(chat, voice={"file_id": "second", "duration": 5}), None)
    assert invoked == [{"chat_id": "6", "file_id": "first"}]
    assert db.farmers.rows["6"]["members"] == [{"name": "Sita", "crop": "default"}]
