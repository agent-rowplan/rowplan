from dataclasses import dataclass
from itertools import chain, islice
from operator import eq, ge, gt, le, lt, ne

from .language import COMPARISONS, MAX_FIELDS, MAX_INT, MAX_NAME, MAX_ROWS, MAX_STEPS, OPS, ORDERS, TERMINAL
from .values import Budget, MAX_BYTES, MAX_PLAN_BYTES, PlanError, encode


@dataclass(frozen=True)
class Table:
    """Host-granted row iterable. Supply fields to validate a plan before reading rows."""
    rows: object
    fields: tuple | None = None


def _name(value):
    return type(value) is str and 0 < len(value) <= MAX_NAME


def _columns(names, path):
    if len(names) > MAX_FIELDS or any(not _name(k) for k in names) or len(set(names)) != len(names):
        raise PlanError("fields", path, "Expected up to 64 distinct column names, each 1 to 128 characters.")
    return tuple(names)


def _check(plan, fields):
    if type(plan) is not dict or set(plan) != {"source", "steps"} or not _name(plan["source"]):
        raise PlanError("shape", "$", "Use exactly source (a name) and steps (an array).")
    steps = plan["steps"]
    if type(steps) is not list or len(steps) > MAX_STEPS:
        raise PlanError("shape", "$.steps", "Use an array of at most 12 steps.")
    for index, step in enumerate(steps):
        at = f"$.steps[{index}]"
        op = step.get("op") if type(step) is dict else None
        if type(op) is not str or op not in OPS:
            raise PlanError("op", at + ".op", "Choose one of " + ", ".join(OPS) + ".")
        args = OPS[op][1]
        if set(step) != {"op", *args}:
            raise PlanError("shape", at, "Expected keys " + ", ".join(("op", *args)) + ".")
        if op in TERMINAL and index < len(steps) - 1:
            raise PlanError("sequence", at, f"{op} must be the last step.")
        for key, kind in args.items():
            value = step[key]
            path = at + "." + key
            if kind in ("field", "fields"):
                names = [value] if kind == "field" else value
                if type(names) is not list or not names:
                    raise PlanError("fields", path, "Provide at least one column.")
                _columns(names, path)
                if fields is not None and any(name not in fields for name in names):
                    raise PlanError("field", path, "Available columns: " + ", ".join(fields))
            elif kind == "cmp" and value not in COMPARISONS:
                raise PlanError("comparison", path, "Choose " + ", ".join(COMPARISONS) + ".")
            elif kind == "order" and value not in ORDERS:
                raise PlanError("order", path, "Choose asc or desc.")
            elif kind == "size" and (type(value) not in (int, float) or not 0 <= value <= MAX_ROWS or int(value) != value):
                raise PlanError("size", path, f"Use an integer from 0 to {MAX_ROWS}.")
            elif kind == "scalar" and type(value) in (dict, list):
                raise PlanError("type", path, "Compare against a scalar JSON value.")
        if op == "select":
            fields = tuple(step["fields"])


def validate(plan, fields=None):
    """Check a plan's structure, sequence and optional input columns, without running it."""
    _check(Budget(MAX_PLAN_BYTES).copy(plan, "$"), None if fields is None else _columns(fields, "$.fields"))


def _rows(source):
    expected = None if source.fields is None else _columns(source.fields, "$.fields")
    budget = Budget()
    for index, row in enumerate(source.rows):
        path = f"$.rows[{index}]"
        if index >= MAX_ROWS:
            raise PlanError("limit", path, "Input exceeds 10000 consumed rows.")
        if type(row) is not dict:
            raise PlanError("type", path, "Expected a row object.")
        if expected is None:
            expected = _columns(row, path)
        if len(row) != len(expected) or not all(key in row for key in expected):
            raise PlanError("fields", path, "All rows must have the same columns.")
        budget.spend(1, path)
        yield budget.copy(row, path)


_COMPARE = dict(zip(COMPARISONS, (eq, ne, gt, ge, lt, le)))


def _category(value):
    if type(value) in (int, float):
        return "number"
    if type(value) is str:
        return "text"
    return type(value).__name__


def _filter(rows, step, at):
    cmp, rhs = step["cmp"], step["value"]
    for row in rows:
        lhs = row[step["field"]]
        if type(lhs) in (list, dict):
            raise PlanError("type", at, "where compares scalar values.")
        same = _category(lhs) == _category(rhs)
        if cmp in ("eq", "ne") and not same:
            keep = cmp == "ne"
        elif cmp not in ("eq", "ne") and (not same or _category(lhs) not in ("number", "text")):
            raise PlanError("type", at, "Ordered comparisons require two numbers or two strings.")
        else:
            keep = _COMPARE[cmp](lhs, rhs)
        if keep:
            yield row


def _select(rows, fields):
    for row in rows:
        yield {name: row[name] for name in fields}


def _sort(rows, step, at):
    buffered = list(rows)
    field = step["field"]
    categories = {_category(row[field]) for row in buffered}
    if len(categories) > 1 or not categories <= {"number", "text"}:
        raise PlanError("type", at, "Sort a column containing only numbers or only strings.")
    return iter(sorted(buffered, key=lambda row: row[field], reverse=step["order"] == "desc"))


def _sum(rows, field, at):
    total = 0
    for row in rows:
        amount = row[field]
        if _category(amount) != "number":
            raise PlanError("type", at, "Sum requires a finite numeric value in every row.")
        total += amount
        if type(total) is int and abs(total) > MAX_INT:
            raise PlanError("value", at, "Sum exceeds the portable integer range.")
        if type(total) is float and not (-float("inf") < total < float("inf")):
            raise PlanError("value", at, "Sum must remain finite.")
    return total


def run(plan, sources):
    """Execute with per-call bindings. Source names are opaque identifiers chosen by the host."""
    plan = Budget(MAX_PLAN_BYTES).copy(plan, "$")
    _check(plan, None)
    name = plan["source"]
    if name not in sources:
        raise PlanError("source", "$.source", "Choose a source granted for this request.")
    source = sources[name]
    if not isinstance(source, Table):
        if type(source) is not list:
            raise PlanError("type", "$.source", "Bind a list of rows or a Table.")
        source = Table(source)
    rows = _rows(source)
    fields = source.fields
    if fields is None:
        first = next(rows, None)
        if first is not None:
            fields = tuple(first)
            rows = chain((first,), rows)
    _check(plan, None if fields is None else _columns(fields, "$.fields"))
    for index, step in enumerate(plan["steps"]):
        at = f"$.steps[{index}]"
        op = step["op"]
        if op == "where":
            rows = _filter(rows, step, at)
        elif op == "select":
            rows = _select(rows, step["fields"])
        elif op == "sort":
            rows = _sort(rows, step, at)
        elif op == "take":
            rows = islice(rows, int(step["n"]))
        elif op == "count":
            return sum(1 for _ in rows)
        elif op == "sum":
            return _sum(rows, step["field"], at)
        elif op == "pluck":
            result = [row[step["field"]] for row in rows]
            break
    else:
        result = list(rows)
    if len(encode(result)) > MAX_BYTES:
        raise PlanError("limit", "$", "Result exceeds the output byte budget.")
    return result
