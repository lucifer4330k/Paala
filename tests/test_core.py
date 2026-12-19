"""Run: python -m pytest tests  (no AWS needed; db/telegram are stubbed)."""
import json
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from weather import frost_risk  # noqa: E402


def night(temps, soil=None, wind=10, cloud=50):
    n = len(temps)
    return {"temperature_2m": temps, "soil_temperature_0cm": soil or temps,
            "wind_speed_10m": [wind] * n, "cloud_cover": [cloud] * n,
            "time": [f"2026-12-20T{18 + i:02d}:00" if 18 + i < 24 else f"2026-12-21T{i - 6:02d}:00"
                     for i in range(n)]}


def test_levels():
    assert frost_risk(night([10, 8, 6, 5]))["level"] == "none"
    assert frost_risk(night([8, 4, 5]))["level"] == "moderate"
    assert frost_risk(night([8, 1.5, 5]))["level"] == "high"
    assert frost_risk(night([3, -1, 2]))["level"] == "severe"


def test_soil_frost_counts_even_if_air_is_above_zero():
    assert frost_risk(night([5, 3, 4], soil=[2, -0.5, 1]))["level"] == "severe"


def test_clear_calm_night_bumps_one_level():
    r = frost_risk(night([8, 4, 5], wind=3, cloud=10))
    assert r["level"] == "high" and r["calm"] and r["clear"]


def test_coldest_hour():
    r = frost_risk(night([8, 6, 3, 2.5, 4, 5, 6, 7, 3.3]))
    assert r["tmin"] == 2.5 and r["coldest_at"] == "21:00"


# ---- webhook onboarding flow with in-memory stubs ----

class ConditionFailed(Exception):
    pass


class FakeTable:
    meta = types.SimpleNamespace(client=types.SimpleNamespace(
        exceptions=types.SimpleNamespace(ConditionalCheckFailedException=ConditionFailed)))

    def __init__(self):
        self.rows = {}

    def put_item(self, Item):
        self.rows[Item["chat_id"]] = dict(Item)

    def get_item(self, Key):
        row = self.rows.get(Key["chat_id"])
        return {"Item": row} if row else {}

    def update_item(self, Key, UpdateExpression, ExpressionAttributeValues, ReturnValues=None,
                    ConditionExpression=None):
        row = self.rows.setdefault(Key["chat_id"], {"chat_id": Key["chat_id"]})
        if ConditionExpression:  # only the one condition webhook uses
            assert ConditionExpression == "step = :want AND attribute_exists(lat)"
            if row.get("step") != ExpressionAttributeValues[":want"] or "lat" not in row:
                raise ConditionFailed()
        for part in UpdateExpression.removeprefix("SET ").split(","):
            field, val = (s.strip() for s in part.split("="))
            row[field] = ExpressionAttributeValues[val]
        return {"Attributes": row}


def load_webhook():
    sent = []
    db = types.ModuleType("db")
    db.farmers = FakeTable()
    tg = types.ModuleType("telegram")
    tg.send_message = lambda chat_id, text, markup=None: sent.append((text, markup))
    tg.call = lambda *a, **k: None
    sys.modules["db"], sys.modules["telegram"] = db, tg
    sys.modules.pop("webhook", None)
    import webhook
    return webhook, db, sent


def event(update, secret="s" * 16):
    return {"headers": {"x-telegram-bot-api-secret-token": secret}, "body": json.dumps(update)}


def test_rejects_wrong_secret():
    webhook, _, sent = load_webhook()
    os.environ["TELEGRAM_SECRET"] = "s" * 16
    assert webhook.handler(event({}, secret="nope"), None)["statusCode"] == 403
    assert not sent


def test_full_onboarding():
    webhook, db, sent = load_webhook()
    os.environ["TELEGRAM_SECRET"] = "s" * 16
    chat = {"id": 42}
    webhook.handler(event({"message": {"chat": chat, "from": {"first_name": "Ramesh"}, "text": "/start"}}), None)
    webhook.handler(event({"callback_query": {"id": "1", "data": "lang:hi", "message": {"chat": chat}}}), None)
    assert sent[-1][1]["keyboard"][0][0]["request_location"] is True
    webhook.handler(event({"message": {"chat": chat, "location": {"latitude": 30.21, "longitude": 74.95}}}), None)
    webhook.handler(event({"callback_query": {"id": "2", "data": "crop:sarson", "message": {"chat": chat}}}), None)
    f = db.farmers.rows["42"]
    assert (f["name"], f["lang"], f["crop"], f["step"], float(f["lat"])) == ("Ramesh", "hi", "sarson", "done", 30.21)
    assert sent[-1][0].startswith("✅")


def test_stale_crop_button_cannot_skip_location():
    webhook, db, sent = load_webhook()
    os.environ["TELEGRAM_SECRET"] = "s" * 16
    chat = {"id": 7}
    webhook.handler(event({"message": {"chat": chat, "from": {"first_name": "A"}, "text": "/start"}}), None)
    webhook.handler(event({"callback_query": {"id": "1", "data": "crop:aloo", "message": {"chat": chat}}}), None)
    assert db.farmers.rows["7"]["step"] == "lang" and "/start" in sent[-1][0]
