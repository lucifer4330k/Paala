import os

import boto3

_ddb = boto3.resource("dynamodb")
farmers = _ddb.Table(os.environ.get("FARMERS_TABLE", "Farmers"))
alerts = _ddb.Table(os.environ.get("ALERTS_TABLE", "Alerts"))


def scan_all(table, **kw):
    items, resp = [], table.scan(**kw)
    items += resp["Items"]
    while "LastEvaluatedKey" in resp:
        resp = table.scan(ExclusiveStartKey=resp["LastEvaluatedKey"], **kw)
        items += resp["Items"]
    return items
