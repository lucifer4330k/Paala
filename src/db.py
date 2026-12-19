import os

import boto3

_ddb = boto3.resource("dynamodb")
farmers = _ddb.Table(os.environ.get("FARMERS_TABLE", "Farmers"))
alerts = _ddb.Table(os.environ.get("ALERTS_TABLE", "Alerts"))
calibration = _ddb.Table(os.environ.get("CALIBRATION_TABLE", "Calibration"))
ConditionFailed = _ddb.meta.client.exceptions.ConditionalCheckFailedException


def scan_all(table, **kw):
    items, resp = [], table.scan(**kw)
    items += resp["Items"]
    while "LastEvaluatedKey" in resp:
        resp = table.scan(ExclusiveStartKey=resp["LastEvaluatedKey"], **kw)
        items += resp["Items"]
    return items


def update(table, key, sets, condition=None, values=None, **kw):
    """SET each field. Names are aliased (#field) so reserved words like name or step are safe."""
    args = dict(Key=key, UpdateExpression="SET " + ", ".join(f"#{k} = :{k}" for k in sets),
                ExpressionAttributeNames={f"#{k}": k for k in sets},
                ExpressionAttributeValues={**{f":{k}": v for k, v in sets.items()}, **(values or {})}, **kw)
    if condition:
        args["ConditionExpression"] = condition
    return table.update_item(**args)


def take_quota(chat_id, today, limit):
    """Count one question for today; False once the farmer has used `limit` today."""
    key, names = {"chat_id": chat_id}, {"#n": "q_n", "#d": "q_day"}
    try:  # same day: count up while under the limit
        farmers.update_item(Key=key, UpdateExpression="SET #n = #n + :one", ExpressionAttributeNames=names,
                            ConditionExpression="#d = :today AND #n < :max",
                            ExpressionAttributeValues={":one": 1, ":today": today, ":max": limit})
        return True
    except ConditionFailed:
        pass
    try:  # first question of a new day: start the count at 1
        farmers.update_item(Key=key, UpdateExpression="SET #n = :one, #d = :today", ExpressionAttributeNames=names,
                            ConditionExpression="attribute_not_exists(#d) OR #d <> :today",
                            ExpressionAttributeValues={":one": 1, ":today": today})
        return True
    except ConditionFailed:
        return False


def loc_key(f):
    return round(float(f["lat"]), 2), round(float(f["lon"]), 2)


def bias_for(key):
    item = calibration.get_item(Key={"loc": f"{key[0]},{key[1]}"}).get("Item")
    return float(item.get("bias", 0)) if item else 0.0
