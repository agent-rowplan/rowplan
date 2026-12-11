"""A fixed-order form for small models. The host binds one table and compiles it to v1."""
from .engine import validate
from .language import closed, plan_schema
from .values import Budget, MAX_PLAN_BYTES, PlanError


def query_schema(columns):
    """columns maps names to text, number, boolean or another host description."""
    # Reuse the plan vocabulary for comparison, order and cardinality.
    ops = plan_schema(fields=list(columns))["properties"]["steps"]["items"]["anyOf"]
    args = {op["properties"]["op"]["const"]: op["properties"] for op in ops}
    field = args["sum"]["field"]
    numeric = [key for key, kind in columns.items() if kind == "number"]

    def choice(label, **props):
        return closed({"kind": {"type": "string", "const": label}, **props})

    answers = [choice("count"), choice("rows"), choice("columns", fields=args["select"]["fields"]),
               choice("values", field=field)]
    if numeric:
        answers.append(choice("sum", field={"type": "string", "enum": numeric}))
    conditions = []
    for name, kind in columns.items():
        comp = args["where"]["cmp"] if kind in ("text", "number") else {"enum": ["eq", "ne"]}
        scalar = {"type": kind if kind != "text" else "string"} if kind in ("text", "number", "boolean") else args["where"]["value"]
        conditions.append(closed({"field": {"const": name}, "cmp": comp, "value": scalar}))
    properties = {"answer": {"anyOf": answers}}
    if conditions:
        properties["filters"] = {"type": "array", "maxItems": 6, "items": {"anyOf": conditions}}
    properties["sort"] = closed({"field": field, "order": args["sort"]["order"]})
    properties["limit"] = args["take"]["n"]
    return {"type": "object", "properties": properties, "required": ["answer"], "additionalProperties": False}


def compile_query(form, source, fields=None):
    form = Budget(MAX_PLAN_BYTES).copy(form, "$")
    if type(form) is not dict or "answer" not in form or set(form) - {"answer", "filters", "sort", "limit"}:
        raise PlanError("shape", "$", "Use answer and optional filters, sort and limit.")
    filters = form.get("filters", [])
    if type(filters) is not list or len(filters) > 6:
        raise PlanError("shape", "$.filters", "Use at most six filters.")
    steps = []
    for index, cond in enumerate(filters):
        if type(cond) is not dict or set(cond) != {"field", "cmp", "value"}:
            raise PlanError("shape", f"$.filters[{index}]", "Supply field, cmp and value.")
        steps.append({"op": "where", **cond})
    if "sort" in form:
        sort = form["sort"]
        if type(sort) is not dict or set(sort) != {"field", "order"}:
            raise PlanError("shape", "$.sort", "Supply field and order.")
        steps.append({"op": "sort", **sort})
    if "limit" in form:
        steps.append({"op": "take", "n": form["limit"]})
    answer = form["answer"]
    modes = {"count": ("count", ()), "rows": (None, ()), "columns": ("select", ("fields",)),
             "values": ("pluck", ("field",)), "sum": ("sum", ("field",))}
    kind = answer.get("kind") if type(answer) is dict else None
    if type(kind) is not str or kind not in modes:
        raise PlanError("shape", "$.answer.kind", "Choose count, rows, columns, values or sum.")
    op, keys = modes[kind]
    if set(answer) != {"kind", *keys}:
        raise PlanError("shape", "$.answer", "Use the arguments declared for the selected answer kind.")
    if op:
        steps.append({"op": op, **{key: answer[key] for key in keys}})
    plan = {"source": source, "steps": steps}
    validate(plan, fields)
    return plan


def query_prompt(task, columns):
    import json
    return "\n".join((
        "Fill in a JSON query for this question: " + task,
        "Columns: " + json.dumps(columns),
        'Choose the answer kind first. count counts rows; sum totals a numeric field; values lists one field; columns returns records with specified fields; rows returns whole records.',
        'Optional filters keep matching rows (field, cmp, value). Use eq, ne, gt, gte, lt, lte. All filters must match.',
        'Only add sort (field, order: asc or desc) if ordering is requested. Only add limit if a maximum row count is requested.',
        'Execute filters, then sort, then limit, then answer. Omit unused options. Output one JSON object.',
        task,
    ))
