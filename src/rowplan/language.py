"""RowPlan v1 vocabulary and the JSON Schema supplied to model decoders."""

MAX_STEPS = 12
MAX_ROWS = 10_000
MAX_FIELDS = 64
MAX_NAME = 128
MAX_INT = (1 << 53) - 1

# Argument kinds drive both the decoder schema and the runtime validator.
OPS = {
    "where": ("Keep rows matching a scalar comparison.", {"field": "field", "cmp": "cmp", "value": "scalar"}),
    "select": ("Keep the named columns, in order.", {"fields": "fields"}),
    "sort": ("Stable sort by one numeric or text column.", {"field": "field", "order": "order"}),
    "take": ("Keep the first n rows.", {"n": "size"}),
    "count": ("Finish and return the number of rows.", {}),
    "sum": ("Finish and return the sum of a numeric column.", {"field": "field"}),
    "pluck": ("Finish and return one column as a list.", {"field": "field"}),
}
COMPARISONS = ("eq", "ne", "gt", "gte", "lt", "lte")
ORDERS = ("asc", "desc")
TERMINAL = frozenset(("count", "sum", "pluck"))


def closed(properties):
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}


def plan_schema(sources=None, fields=None):
    """Scope fields to a single table (or to columns shared by all named tables)."""
    name = {"type": "string", "minLength": 1, "maxLength": MAX_NAME}
    field = {**name, **({"enum": list(fields)} if fields else {})}
    schema = {
        "field": field,
        "fields": {"type": "array", "items": field, "minItems": 1, "maxItems": MAX_FIELDS, "uniqueItems": True},
        "cmp": {"type": "string", "enum": list(COMPARISONS)},
        "order": {"type": "string", "enum": list(ORDERS)},
        "size": {"type": "integer", "minimum": 0, "maximum": MAX_ROWS},
        "scalar": {"type": ["string", "number", "boolean", "null"]},
    }
    variants = []
    for op, (description, args) in OPS.items():
        variant = closed({"op": {"type": "string", "const": op},
                          **{key: schema[kind] for key, kind in args.items()}})
        variant["description"] = description
        variants.append(variant)
    return closed({"source": {**name, **({"enum": list(sources)} if sources else {})},
                   "steps": {"type": "array", "items": {"anyOf": variants}, "maxItems": MAX_STEPS}})
