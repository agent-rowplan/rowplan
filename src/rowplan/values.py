"""Limits on JSON crossing the execution boundary."""
import json
import math

from .language import MAX_INT

MAX_BYTES = 1_048_576
MAX_PLAN_BYTES = 16_384
MAX_DEPTH = 16
MAX_NODES = 100_000
MAX_WIRE = 2 * MAX_BYTES


class PlanError(ValueError):
    def __init__(self, code, path, message):
        self.code, self.path, self.message = code, path, message
        super().__init__(f"{code} at {path}: {message}")

    def as_dict(self):
        return {"code": self.code, "path": self.path, "message": self.message}


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


class Budget:
    """Copy plain JSON. Account for strings, keys, nodes and aggregate bytes across rows."""
    def __init__(self, cap=MAX_BYTES):
        self.left = cap
        self.nodes = MAX_NODES

    def spend(self, cost, path):
        self.left -= cost
        if self.left < 0:
            raise PlanError("limit", path, "Data exceeds the byte budget.")

    def copy(self, value, path, depth=0):
        self.nodes -= 1
        if self.nodes < 0 or depth > MAX_DEPTH:
            raise PlanError("limit", path, "Data exceeds the node or nesting budget.")
        kind = type(value)
        if kind is str:
            if len(value) > self.left:
                raise PlanError("limit", path, "String exceeds the byte budget.")
            try:
                self.spend(len(encode(value)), path)
            except UnicodeEncodeError:
                raise PlanError("value", path, "Expected valid Unicode.") from None
            return value
        if kind in (list, dict):
            self.spend(2 + max(0, len(value) - 1), path)
            if kind is list:
                return [self.copy(item, path, depth + 1) for item in value]
            result = {}
            for name, item in value.items():
                if type(name) is not str:
                    raise PlanError("type", path, "Object keys must be strings.")
                self.copy(name, path, depth + 1)
                self.spend(1, path)
                result[name] = self.copy(item, path, depth + 1)
            return result
        if kind is int and abs(value) > MAX_INT:
            raise PlanError("value", path, "Integer exceeds the portable JSON integer range.")
        if kind is float and not math.isfinite(value):
            raise PlanError("value", path, "Expected a finite number.")
        if kind not in (bool, int, float, type(None)):
            raise PlanError("type", path, "Expected plain JSON data.")
        self.spend(len(encode(value)), path)
        return value


def decode(raw, cap=MAX_WIRE):
    if type(raw) not in (bytes, str) or len(raw) > cap:
        raise PlanError("limit", "$", "Expected a bounded UTF-8 JSON message.")
    def unique(pairs):
        result = {}
        for key, val in pairs:
            if key in result:
                raise PlanError("json", "$", "Repeated object key.")
            result[key] = val
        return result
    def bad_constant(_):
        raise PlanError("json", "$", "Expected a finite JSON number.")
    try:
        if type(raw) is bytes:
            raw = raw.decode("utf-8")
        if len(raw.encode("utf-8")) > cap:
            raise PlanError("limit", "$", "Message exceeds the wire budget.")
        # Enforce nesting before handing the message to the recursive JSON parser.
        depth = 0
        quoted = escaped = False
        for char in raw:
            if quoted:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    quoted = False
            elif char == '"':
                quoted = True
            elif char in "[{":
                depth += 1
                if depth > MAX_DEPTH + 8:
                    raise PlanError("limit", "$", "Message nesting exceeds the wire limit.")
            elif char in "]}":
                depth -= 1
        return json.loads(raw, object_pairs_hook=unique, parse_constant=bad_constant)
    except PlanError:
        raise
    except (UnicodeError, ValueError, RecursionError):
        raise PlanError("json", "$", "Expected valid UTF-8 JSON.") from None
