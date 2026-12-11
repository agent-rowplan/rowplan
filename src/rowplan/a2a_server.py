"""Optional synchronous A2A 1.0 agent using the official SDK's message-only workflow."""
import asyncio

from a2a.helpers import get_data_parts, new_data_message
from a2a.server.agent_execution import AgentExecutor
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill
from a2a.utils.errors import TaskNotCancelableError
from starlette.applications import Starlette

from .api import execute
from .values import PlanError


class RowPlanExecutor(AgentExecutor):
    def __init__(self, evaluate=execute):
        self.evaluate = evaluate

    async def execute(self, context, event_queue):
        parts = context.message.parts if context.message else []
        if len(parts) != 1 or not parts[0].HasField("data"):
            error = PlanError("shape", "$.parts", "Supply one JSON data part for the advertised skill.")
            result = {"ok": False, "error": error.as_dict()}
        else:
            result = await asyncio.to_thread(self.evaluate, get_data_parts(parts)[0])
        await event_queue.enqueue_event(new_data_message(result, media_type="application/json",
                                                        context_id=context.context_id))

    async def cancel(self, context, event_queue):
        raise TaskNotCancelableError("RowPlan returns an immediate message.")


def make_app(base_url, *, compute=False):
    """Mount behind a host-managed gateway. base_url is fixed deployment configuration."""
    evaluate = execute
    skill = AgentSkill(id="rowplan_v1", name="Run a row plan", tags=["data"],
                       description="Send one JSON data part with plan and inputs.")
    if compute:
        from .compute import execute_compute
        evaluate = execute_compute
        skill = AgentSkill(id="compute_python", name="Run a Python computation", tags=["compute"],
                           description="Send one JSON data part with code and data. End the snippet with its result.")
    card = AgentCard(
        name="RowPlan", description=skill.description,
        version="0.2.0", capabilities=AgentCapabilities(),
        supported_interfaces=[AgentInterface(url=base_url.rstrip("/") + "/rpc",
                                             protocol_binding="JSONRPC", protocol_version="1.0")],
        default_input_modes=["application/json"], default_output_modes=["application/json"],
        skills=[skill],
    )
    handler = DefaultRequestHandler(agent_executor=RowPlanExecutor(evaluate), task_store=InMemoryTaskStore(), agent_card=card)
    return Starlette(routes=[*create_agent_card_routes(card), *create_jsonrpc_routes(handler, rpc_url="/rpc")])
