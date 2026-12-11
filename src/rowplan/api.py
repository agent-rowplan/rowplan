"""One result envelope for command line, protocols and a Lambda Function URL."""
import base64
import binascii

from .engine import run
from .language import closed, plan_schema
from .values import MAX_WIRE, PlanError, decode, encode


def request_schema():
    return closed({"plan": plan_schema(), "inputs": {"type": "object", "additionalProperties": {
        "type": "array", "items": {"type": "object"}}}})


def execute(request):
    try:
        if type(request) is not dict or set(request) != {"plan", "inputs"} or type(request["inputs"]) is not dict:
            raise PlanError("shape", "$", "Supply exactly plan and inputs. Bind each source name to a row array.")
        if any(type(rows) is not list for rows in request["inputs"].values()):
            raise PlanError("type", "$.inputs", "Each inline input must be an array of rows.")
        return {"ok": True, "value": run(request["plan"], request["inputs"])}
    except PlanError as exc:
        return {"ok": False, "error": exc.as_dict()}


def execute_bytes(data, *, executor=execute):
    try:
        return executor(decode(data))
    except PlanError as exc:
        return {"ok": False, "error": exc.as_dict()}


def lambda_handler(event, context):
    """AWS Lambda Function URL or API Gateway v2 proxy event."""
    return _http(event, execute)


def compute_lambda_handler(event, context):
    """Explicit compute-only endpoint with the same proxy event and response envelope."""
    from .compute import execute_compute
    return _http(event, execute_compute)


def _http(event, executor):
    if event.get("requestContext", {}).get("http", {}).get("method") != "POST":
        return {"statusCode": 405, "headers": {"allow": "POST"}, "body": ""}
    body = event.get("body")
    if event.get("isBase64Encoded"):
        try:
            if type(body) is not str or len(body) > 4 * ((MAX_WIRE + 2) // 3):
                raise ValueError
            body = base64.b64decode(body, validate=True)
        except (binascii.Error, ValueError):
            body = None
    result = execute_bytes(body, executor=executor)
    return {"statusCode": 200 if result["ok"] else 400, "headers": {"content-type": "application/json"},
            "body": encode(result).decode("utf-8")}
