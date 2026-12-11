"""Optional Model Context Protocol server exposing a single read-only tool."""
import asyncio

from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.types import CallToolResult, TextContent, Tool, ToolAnnotations

from .api import execute, request_schema
from .engine import Table, run
from .query import compile_query, query_schema
from .values import PlanError, encode


def _server(tool_name, description, schema, evaluate, *, threaded=False):
    server = Server("rowplan")

    @server.list_tools()
    async def list_tools():
        return [Tool(name=tool_name, description=description, inputSchema=schema,
                     annotations=ToolAnnotations(readOnlyHint=True))]

    @server.call_tool(validate_input=False)
    async def call(name, arguments):
        if name != tool_name:
            raise ValueError("Unknown tool")
        result = await asyncio.to_thread(evaluate, arguments) if threaded else evaluate(arguments)
        return CallToolResult(isError=not result["ok"], structuredContent=result,
                              content=[TextContent(type="text", text=encode(result).decode("utf-8"))])
    return server


def make_server():
    return _server("rowplan_v1", "Run a bounded data pipeline over supplied rows.", request_schema(), execute)


def make_table_server(source, columns, table_factory):
    """A process scoped to one authorized dataset. Open a fresh binding on each tool call."""
    def evaluate(form):
        try:
            plan = compile_query(form, source, columns)
            supplied = table_factory()
            rows = supplied.rows if isinstance(supplied, Table) else supplied
            return {"ok": True, "value": run(plan, {source: Table(rows, tuple(columns))})}
        except PlanError as exc:
            return {"ok": False, "error": exc.as_dict()}
    return _server("query_rows", "Query the " + source + " table.", query_schema(columns), evaluate)


def make_compute_server():
    from .compute import compute_schema, execute_compute
    return _server("compute_python", "Run a bounded Python snippet on JSON data.", compute_schema(), execute_compute,
                   threaded=True)


async def serve(*, compute=False):
    server = make_compute_server() if compute else make_server()
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())
