"""Optional LangChain middleware and LangGraph tool-node wrappers."""

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage
from langgraph.prebuilt import ToolNode

from .kernel import ToolCall
from .session import SessionGuard


class BoundTallyMiddleware(AgentMiddleware):
    """Install closest to the actual tool handler. Use one guard per task."""

    def __init__(self, guard: SessionGuard):
        self.guard = guard

    def _prepare(self, request):
        raw = request.tool_call
        name, args, identifier = raw.get("name"), raw.get("args"), raw.get("id")
        if not isinstance(identifier, str) or not identifier:
            raise ValueError("tool call ID is required")
        if (
            not isinstance(name, str)
            or type(args) is not dict
            or request.tool is None
            or request.tool.name != name
            or any(type(k) is not str for k in args)
        ):
            return ToolMessage(content="Refused by BoundTally", tool_call_id=identifier, status="error")
        decision = self.guard.admit(ToolCall(name, args))
        if not decision.allowed or not isinstance(decision.result, ToolCall):
            return ToolMessage(content="Refused by BoundTally", tool_call_id=identifier, status="error")
        approved = decision.result
        return request.override(
            tool_call={"name": approved.tool, "args": dict(approved.args), "id": identifier, "type": "tool_call"}
        )

    def wrap_tool_call(self, request, handler):
        prepared = self._prepare(request)
        return prepared if isinstance(prepared, ToolMessage) else handler(prepared)

    async def awrap_tool_call(self, request, handler):
        prepared = self._prepare(request)
        return prepared if isinstance(prepared, ToolMessage) else await handler(prepared)

    def tool_node(self, tools):
        """Construct a LangGraph node with the same policy for sync and async calls."""
        return ToolNode(tools, wrap_tool_call=self.wrap_tool_call, awrap_tool_call=self.awrap_tool_call)
