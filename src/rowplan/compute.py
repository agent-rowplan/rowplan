"""Optional, bounded Python-subset execution. The host selects this entry point."""
from contextlib import nullcontext

from .language import closed
from .values import Budget, PlanError

MAX_CODE_BYTES = 16_384


def _monty():
    try:
        import pydantic_monty
    except ModuleNotFoundError as exc:
        if exc.name != "pydantic_monty":
            raise
        raise PlanError("dependency", "$", "Install the compute extra on a Python 3.11+ worker.") from None
    return pydantic_monty


def compute_pool():
    """Enter once in a warm host. Up to two workers can serve independent sessions."""
    return _monty().Monty(max_processes=2, checkout_timeout=2.0, request_timeout=3.0)


def compute(code, data=None, *, pool=None):
    """Run a Python snippet with one JSON input named data. Return its last expression."""
    if type(code) is not str or not code or len(code) > MAX_CODE_BYTES:
        raise PlanError("code", "$.code", "Supply 1 to 16384 UTF-8 bytes of Python source.")
    try:
        length = len(code.encode("utf-8"))
    except UnicodeEncodeError:
        raise PlanError("code", "$.code", "Source must be valid Unicode.") from None
    if length > MAX_CODE_BYTES:
        raise PlanError("limit", "$.code", "Source exceeds 16384 UTF-8 bytes.")
    inputs = {"data": Budget().copy(data, "$.data")}
    runtime = _monty()
    limits = {"max_memory": 8_000_000, "max_feed_duration_secs": 0.5,
              "max_recursion_depth": 64, "max_suspensions": 64, "max_total_sleep_secs": 0.0}
    try:
        with (compute_pool() if pool is None else nullcontext(pool)) as workers:
            with workers.checkout(limits=limits) as session:
                result = session.feed_run(code, inputs=inputs,
                                          print_callback=runtime.CollectString(max_bytes=4096))
    except runtime.MontySyntaxError as exc:
        raise PlanError("syntax", "$.code", exc.display("type-msg")[:512]) from None
    except runtime.MontyRuntimeError as exc:
        limited = isinstance(exc.exception(), (MemoryError, TimeoutError, RecursionError))
        raise PlanError("limit" if limited else "runtime", "$.code", exc.display("type-msg")[:512]) from None
    except runtime.MontyCrashedError:
        raise PlanError("worker", "$.code", "The compute worker stopped before producing a result.") from None
    except TimeoutError:
        raise PlanError("busy", "$", "A compute worker was unavailable before the checkout deadline.") from None
    except (runtime.MontyConversionError, TypeError, OverflowError, ValueError) as exc:
        raise PlanError("value", "$.result", str(exc)[:512]) from None
    except (runtime.MontyError, OSError, RuntimeError):
        raise PlanError("worker", "$", "The compute worker could not serve this request.") from None
    return Budget().copy(result, "$.result")


def compute_schema():
    return closed({"code": {"type": "string", "minLength": 1, "maxLength": MAX_CODE_BYTES,
                            "description": "Python snippet. Use data as input and end with a JSON-valued expression."},
                   "data": {"description": "JSON input bound to the name data."}})


def execute_compute(request):
    try:
        if type(request) is not dict or set(request) != {"code", "data"}:
            raise PlanError("shape", "$", "Supply exactly code and data.")
        return {"ok": True, "value": compute(request["code"], request["data"])}
    except PlanError as exc:
        return {"ok": False, "error": exc.as_dict()}
