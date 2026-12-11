"""Ground a small model in one granted source and its actual columns."""
import json

from .language import OPS


def agent_prompt(task, source, columns):
    """columns is a host-supplied mapping from field name to a short type description."""
    instructions = [
        "Translate the request into a RowPlan JSON pipeline. Return only the JSON object.",
        "Request: " + task,
        "Source: " + json.dumps(source, ensure_ascii=False),
        "Columns and types: " + json.dumps(columns, ensure_ascii=False),
        'Make an object with keys "source" and "steps". Place only necessary steps in execution order.',
        "Each step has an op and the listed arguments. Use literal column names.",
    ]
    for name, (description, args) in OPS.items():
        instructions.append(name + "(" + ", ".join(args) + ") — " + description)
    instructions.extend([
        "Comparison names: eq = equal, ne = unequal, gt = greater, gte = at least, lt = less, lte = at most.",
        "Sort order is asc or desc. Booleans are true and false. Do not quote numbers or booleans.",
        "A list of values uses pluck. A list of records uses select or the existing rows.",
        'Use {"op":"OPERATION", ...arguments} for each step. Finish as soon as the request is satisfied.',
        "Request: " + task,
    ])
    return "\n".join(instructions)
