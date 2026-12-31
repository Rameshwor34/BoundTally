import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest

from boundtally import CapabilitySet, Charge, EffectRegistry, Grant, Kernel, RobustLedger, ToolCall, ToolSpec, ValueStore
from boundtally.session import SessionGuard


def example(**options):
    registry = EffectRegistry()
    registry.register(ToolSpec("pay", frozenset({"amount"}), price=lambda a: [Charge("cash", a["amount"], 0, "x")]))
    registry.register(ToolSpec("read", frozenset()))
    registry.register(ToolSpec("notes", frozenset()))
    kernel = Kernel(
        registry, CapabilitySet(Grant(t) for t in registry.specs), RobustLedger("job", {"cash": 100}), ValueStore()
    )
    return SessionGuard(kernel, reads={"read", "notes"}, effects={"pay"}, **options)


def test_flow_state_isolated():
    a, b = [example(sensitive={"read"}, untrusted={"notes"}) for _ in range(2)]
    for name in ("read", "notes"):
        assert a.admit(ToolCall(name, {})).allowed
    pay = ToolCall("pay", {"amount": 5})
    assert a.admit(pay).reason == "mixed_sources"
    assert b.admit(pay).allowed
    assert a.kernel.ledger.exposure("cash") == 0


def test_one_shot_and_concurrency():
    guard = example(permitted_effects=["pay"])
    assert not guard.admit(ToolCall("pay", {"amount": 101})).allowed
    with ThreadPoolExecutor(8) as pool:
        decisions = list(pool.map(lambda _: guard.admit(ToolCall("pay", {"amount": 3})), range(40)))
    assert sum(d.allowed for d in decisions) == 1
    assert guard.kernel.ledger.exposure("cash") == 3
    assert example(permitted_effects=[]).admit(ToolCall("pay", {"amount": 2})).reason == "task_scope"
    with pytest.raises(ValueError):
        example(permitted_effects=["other"])
    with pytest.raises(ValueError):
        SessionGuard(guard.kernel, effects={"pay"})
    assert example(max_effects=0).admit(ToolCall("pay", {"amount": 2})).reason == "effect_limit"


def test_telemetry_failure_never_changes_budget():
    class Broken:
        def start_as_current_span(self, _):
            raise RuntimeError

    guard = example(tracer=Broken())
    assert guard.admit(ToolCall("pay", {"amount": 100})).allowed
    assert guard.admit(ToolCall("pay", {"amount": 1})).reason == "budget"


def test_telemetry_minimal():
    pytest.importorskip("opentelemetry.sdk.trace")
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    collector = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(collector))
    guard = example(tracer=provider.get_tracer("test"))
    guard.admit(ToolCall("pay", {"amount": 50}))
    guard.admit(ToolCall("pay", {"amount": 500}))
    spans = collector.get_finished_spans()
    assert [s.attributes["boundtally.verdict"] for s in spans] == ["allow", "deny"]
    assert all(set(s.attributes) == {"boundtally.verdict", "boundtally.reason", "boundtally.effect"} for s in spans)
    provider.shutdown()


@pytest.mark.parametrize("async_mode", [False, True])
def test_compiled_tool_graph(async_mode):
    pytest.importorskip("langchain")
    from langchain_core.messages import AIMessage
    from langchain_core.tools import tool
    from langgraph.graph import END, START, MessagesState, StateGraph

    from boundtally.langchain import BoundTallyMiddleware

    sent = []

    @tool
    def pay(amount: int) -> str:
        """Record a synthetic payment."""
        sent.append(amount)
        return "done"

    guard = example()
    middleware = BoundTallyMiddleware(guard)
    graph = StateGraph(MessagesState)
    graph.add_node("tools", middleware.tool_node([pay]))
    graph.add_edge(START, "tools")
    graph.add_edge("tools", END)
    app = graph.compile()
    message = AIMessage(content="", tool_calls=[dict(name="pay", args={"amount": 60}, id=f"c{i}") for i in (1, 2)])
    data = {"messages": [message]}
    result = asyncio.run(app.ainvoke(data)) if async_mode else app.invoke(data)
    assert sent == [60]
    assert sorted(m.status for m in result["messages"][1:]) == ["error", "success"]
    assert guard.kernel.ledger.exposure("cash") == 60


def test_langchain_agent_enforces_before_dispatch():
    pytest.importorskip("langchain")
    from langchain.agents import create_agent
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage
    from langchain_core.tools import tool

    from boundtally.langchain import BoundTallyMiddleware

    class Model(GenericFakeChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    sent = []

    @tool
    def pay(amount: int) -> str:
        """Record a synthetic payment."""
        sent.append(amount)
        return "sent"

    messages = [AIMessage(content="", tool_calls=[dict(name="pay", args={"amount": n}, id=str(n))]) for n in (80, 40)]
    guard = example()
    agent = create_agent(
        Model(messages=iter([*messages, AIMessage(content="done")])),
        tools=[pay],
        middleware=[BoundTallyMiddleware(guard)],
    )
    result = agent.invoke({"messages": [("user", "synthetic task")]})
    assert sent == [80]
    assert result["messages"][-2].status == "error"
    assert guard.kernel.ledger.exposure("cash") == 80


@pytest.mark.parametrize("index,expected", [(1, "success"), (2, "session_closed"), (3, "simulated")])
def test_documented_example_runs_in_a_clean_directory(tmp_path, index, expected):
    import subprocess
    import sys
    from pathlib import Path

    if index == 1:
        pytest.importorskip("langchain")
    doc = Path(__file__).parents[1] / "docs" / "INTEGRATIONS.md"
    snippet = doc.read_text(encoding="utf8").split("```python\n")[index].split("\n```", 1)[0]
    subprocess.run([sys.executable, "-I", "-m", "boundtally.cli", "init"], cwd=tmp_path, check=True)
    result = subprocess.run(
        [sys.executable, "-I", "-c", snippet], cwd=tmp_path, check=True, text=True, capture_output=True, timeout=45
    )
    assert result.stdout.strip() == expected


def test_exact_one_time_grants_and_sync_wrapper():
    from boundtally.session import Refused

    planned = {"amount": 15}
    guard = example(authorized_calls=[ToolCall("pay", planned), ToolCall("pay", {"amount": 11})])
    planned["amount"] = 10
    sent = []

    @guard.tool("pay")
    def pay(amount=15):
        sent.append(amount)
        return amount

    for amount in (10, 15.0, True, 16, float("inf")):
        with pytest.raises(Refused):
            pay(amount)
    assert pay() == 15
    with pytest.raises(Refused, match="effect_mismatch"):
        pay(15)
    assert pay(amount=11) == 11
    assert sent == [15, 11]
    assert guard.kernel.ledger.exposure("cash") == 26
    with pytest.raises(ValueError):
        example(authorized_calls=[ToolCall("notes", {})])
    with pytest.raises(ValueError):
        example(authorized_calls=[ToolCall("pay", {"amount": 3})] * 2)
    with pytest.raises(TypeError):
        guard.tool("pay")(lambda *a: a)


def test_exact_grants_in_async_tools_and_failed_handler():
    from boundtally.session import Refused

    guard = example(authorized_calls=[ToolCall("pay", {"amount": 9})])
    sent = []

    @guard.tool("pay")
    async def pay(amount):
        sent.append(amount)
        await asyncio.sleep(0)
        raise RuntimeError("uncertain outcome")

    async def batch():
        return await asyncio.gather(*[pay(9) for _ in range(12)], return_exceptions=True)

    results = asyncio.run(batch())
    assert sent == [9]
    assert sum(isinstance(r, Refused) for r in results) == 11
    assert guard.kernel.ledger.exposure("cash") == 9


def test_minimal_log_has_no_arguments_or_caller_names(tmp_path):
    from boundtally import AuditLog

    log = AuditLog(tmp_path / "events.jsonl", decisions_only=True)
    guard = example(authorized_calls=[])
    guard.kernel.audit = log
    guard.admit(ToolCall("private-name", {"message": "private-value"}))
    guard.admit(ToolCall("pay", {"amount": 15}))
    guard.admit(ToolCall("notes", {}))
    assert "private" not in log.path.read_text()
    assert "amount" not in log.path.read_text()
    assert AuditLog.verify(log.entries, log.head)
    assert [e["event"]["reason"] for e in log.entries] == ["unclassified", "effect_mismatch", "ok"]


@pytest.mark.parametrize("value", [-1, True, 1.0, "3"])
def test_task_limits_require_integers(value):
    with pytest.raises(ValueError, match="call limit"):
        example(max_calls=value)
    with pytest.raises(ValueError, match="lifetime"):
        example(lifetime_seconds=value)


def test_lifetime_boundary_is_checked_after_lock_acquisition(monkeypatch):
    now = 999
    monkeypatch.setattr("boundtally.session.monotonic_ns", lambda: now)
    with pytest.raises(ValueError, match="lifetime"):
        example(lifetime_seconds=0)
    guard = example(lifetime_seconds=1)
    now += 999_999_999
    assert guard.admit(ToolCall("read", {})).allowed
    now += 1
    assert guard.admit(ToolCall("pay", {"amount": 8})).reason == "session_expired"
    assert guard.admit(ToolCall("notes", {})).reason == "session_expired"
    assert guard.kernel.ledger.exposure("cash") == 0


def test_read_and_effect_quota_is_shared_across_threads():
    guard = example(max_calls=7)
    assert example(max_calls=0).admit(ToolCall("read", {})).reason == "call_limit"
    assert guard.admit(ToolCall("pay", {"amount": 101})).reason == "budget"
    assert guard.admit(ToolCall("read", {})).allowed
    assert guard.admit(ToolCall("pay", {"amount": 2})).allowed
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(lambda _: guard.admit(ToolCall("notes", {})), range(40)))
    assert sum(d.allowed for d in results) == 5
    assert guard.admit(ToolCall("pay", {"amount": 3})).reason == "call_limit"
    assert guard.kernel.ledger.exposure("cash") == 2


def test_close_is_permanent_and_retains_committed_exposure():
    guard = example()
    assert guard.admit(ToolCall("pay", {"amount": 4})).allowed
    guard.close()
    guard.close()
    assert guard.admit(ToolCall("read", {})).reason == "session_closed"
    assert guard.admit(ToolCall("pay", {"amount": 2})).reason == "session_closed"
    assert guard.kernel.ledger.exposure("cash") == 4


def test_nested_admission_cannot_reuse_allowance():
    guard = example(max_calls=1)
    nested = []

    def rule(call):
        nested.append(guard.admit(ToolCall("read", {})).reason)

    guard.kernel.rules = (rule,)
    assert guard.admit(ToolCall("pay", {"amount": 1})).allowed
    assert nested == ["admission_in_progress"]
    assert guard.admit(ToolCall("read", {})).reason == "call_limit"
