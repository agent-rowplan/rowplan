"""Trusted application adapters. Plans cannot construct a path, URL or stream."""
import csv
from datetime import date
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .engine import Table, _columns
from .values import MAX_BYTES, PlanError, decode


def json_rows(file, path=()):
    """Read a bounded UTF-8 JSON document from an open binary file and select its row array."""
    data = decode(file.read(MAX_BYTES + 1), MAX_BYTES)
    for key in path:
        if type(data) is not dict or key not in data:
            raise PlanError("field", "$.input", "Configured record path is missing.")
        data = data[key]
    if type(data) is not list:
        raise PlanError("type", "$.input", "Configured JSON value must be an array of rows.")
    return Table(data)


def _lines(file):
    remaining = MAX_BYTES
    while True:
        line = file.readline(remaining + 1)
        if not line:
            return
        if type(line) is not bytes:
            raise PlanError("type", "$.input", "Open streams in binary mode.")
        remaining -= len(line)
        if remaining < 0:
            raise PlanError("limit", "$.input", "Stream exceeds the byte limit.")
        try:
            yield line.decode("utf-8")
        except UnicodeError:
            raise PlanError("value", "$.input", "Expected UTF-8 stream data.") from None


def ndjson_rows(file, fields=None):
    """Read complete JSON objects lazily. Blank lines are ignored."""
    rows = (decode(line, MAX_BYTES) for line in _lines(file) if line.strip())
    return Table(rows, None if fields is None else tuple(fields))


def csv_rows(file):
    """Preserve CSV cells as text. Supports quoted newlines and validates row width."""
    reader = csv.reader(_lines(file), strict=True)
    try:
        fields = _columns(next(reader, []), "$.header")
    except csv.Error:
        raise PlanError("csv", "$.header", "Invalid CSV header.") from None

    def records():
        try:
            for row in reader:
                if len(row) != len(fields):
                    raise PlanError("fields", "$.input", "CSV record width differs from the header.")
                yield dict(zip(fields, row))
        except csv.Error:
            raise PlanError("csv", "$.input", "Invalid or oversized CSV field.") from None
    return Table(records(), fields)


def dataframe_rows(frame):
    """Read a trusted pandas DataFrame incrementally. Ignore its index."""
    import pandas as pd

    if not isinstance(frame, pd.DataFrame):
        raise TypeError("Expected a pandas DataFrame.")
    fields = _columns(frame.columns, "$.columns")

    def cell(value):
        if value is pd.NA or value is pd.NaT or (type(value) is float and value != value):
            return None
        if isinstance(value, date):
            return value.isoformat()
        if type(value).__module__.split(".")[0] == "numpy" and hasattr(value, "item"):
            native = value.item()
            if type(native) is type(value):
                raise PlanError("type", "$.input", "Convert the extended-precision cell to a portable JSON type.")
            return cell(native)
        return value

    return Table((dict(zip(fields, (cell(v) for v in values)))
                  for values in frame.itertuples(index=False, name=None)), fields)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def https_json_rows(configured_url, *, path=(), timeout=5):
    """Fetch a trusted, deployment-configured HTTPS endpoint. Never pass model-generated URLs."""
    dest = urlsplit(configured_url)
    if dest.scheme != "https" or not dest.hostname or dest.username is not None or dest.password is not None:
        raise PlanError("source", "$.input", "Configure an absolute HTTPS URL without embedded credentials.")
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    request = Request(configured_url, headers={"Accept": "application/json", "Accept-Encoding": "identity"})
    try:
        with opener.open(request, timeout=timeout) as response:
            if response.headers.get_content_type() != "application/json":
                raise PlanError("type", "$.input", "Expected an application/json response.")
            return json_rows(response, path)
    except (URLError, OSError):
        raise PlanError("upstream", "$.input", "Configured HTTPS source was unavailable.") from None
