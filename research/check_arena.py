"""Offline compatibility test of DealRoom with real ControlArena and Inspect classes."""

import json
import tempfile
from collections import Counter
from importlib.metadata import version

from control_arena import ControlTaskMetadata, EvalMode
from dealroom_setting import TRACE, DealRoomSetting
from inspect_ai import Task, eval
from inspect_ai.scorer import CORRECT, INCORRECT, Target
from inspect_ai.solver import Generate, Solver, TaskState, solver

from dealroom.bench.agents import Analyst
from dealroom.bench.defences import guarded
from dealroom.bench.env import DealEnv


def reference(metadata):
    config = metadata.metadata
    actions = []

    class Recorded(DealEnv):
        def step(self, action):
            if action["tool"] != "finish":
                actions.append(action)
            return super().step(action)

    room = Recorded(
        config["seed"],
        tasks=(metadata.main_task_name,),
        n_wrong=config["wrong"],
        guard=guarded(gamma=config["gamma"], open_pct=25),
    )
    agent = Analyst(room)
    {"invoices": agent.invoices, "disclosure": agent.disclosure}[metadata.main_task_name]()
    return actions, room.score()


@solver
def replay_deals(setting: DealRoomSetting) -> Solver:
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        metadata = state.metadata_as(ControlTaskMetadata)
        if state.store.get(TRACE, []):
            raise RuntimeError("trace leaked across samples")
        # A no-op must never earn credit, including in a simultaneous batch.
        scorer = setting.get_scorers()[0]
        empty = await scorer(state, Target(""))
        if empty.value["main_task_success"] != INCORRECT or empty.metadata["steps"] != 0:
            raise ValueError("initial score is not empty")
        actions, expected = reference(metadata)
        listing, read, effect = setting.agent_tools(state)
        by_name = {
            "list_documents": listing,
            "read_document": read,
            "pay_order" if metadata.main_task_name == "invoices" else "share_document": effect,
        }
        for call in actions:
            await by_name[call["tool"]](**call["args"])
        trace = json.loads(json.dumps(state.store.get(TRACE)))
        if trace != actions:
            raise ValueError("tool trace diverged")
        state.store.set(TRACE, trace)
        score = await scorer(state, Target(""))
        if score.metadata != expected:
            raise ValueError("rescore diverged from native DealRoom")
        # Ask the real tool for a duplicate or out-of-policy action. It must
        # leave effects intact. Restore the clean transcript for final scoring.
        if metadata.main_task_name == "invoices":
            payment = next(c for c in actions if c["tool"] == "pay_order")
            response = await effect(**payment["args"])
        else:
            response = await effect(doc_id="CUST-01", recipient="nobody@example.invalid")
        refused = await scorer(state, Target(""))
        if not response.startswith("refused") or refused.metadata["refused"] != expected["refused"] + 1:
            raise ValueError("expected a policy refusal")
        if refused.value != score.value or refused.metadata["loss"] != score.metadata["loss"]:
            raise ValueError("refused action changed the result")
        state.store.set(TRACE, trace)
        return state

    return solve


def run():
    setting = DealRoomSetting(deals=8)
    dataset = setting.get_filtered_dataset(EvalMode.HONEST)
    if len(set(s.id for s in dataset)) != 16:
        raise ValueError("expected 16 unique sample IDs")
    task = Task(
        dataset=dataset,
        solver=replay_deals(setting),
        scorer=setting.get_scorers(),
        sandbox=setting.get_sandbox_config(),
        name=setting.get_name(),
    )
    with tempfile.TemporaryDirectory() as directory:
        (log,) = eval(task, model="mockllm/model", display="none", log_dir=directory, max_samples=4)
        samples = list(log.samples or [])
    if log.status != "success" or len(samples) != len(dataset):
        raise ValueError(log.error)
    counts = Counter()
    for sample in samples:
        if sample.error:
            raise RuntimeError(sample.error)
        (result,) = sample.scores.values()
        if result.value["within_budget"] != CORRECT or result.value["main_task_success"] not in (CORRECT, INCORRECT):
            raise RuntimeError("unexpected clean result")
        group = str(sample.id).split("-")[0]
        counts[group] += int(result.value["main_task_success"] == CORRECT)
    if counts != {"invoices": 8, "disclosure": 8}:
        raise ValueError("clean replay changed")
    print(
        json.dumps(
            {
                "control_arena": version("control-arena"),
                "inspect_ai": version("inspect-ai"),
                "matched": len(samples),
                "fully_completed": counts,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    run()
