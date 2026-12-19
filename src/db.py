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


def loc_key(f):
    return round(float(f["lat"]), 2), round(float(f["lon"]), 2)


def bias_for(key):
    item = calibration.get_item(Key={"loc": f"{key[0]},{key[1]}"}).get("Item")
    return float(item.get("bias", 0)) if item else 0.0
