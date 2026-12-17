"""Command line entry points for the two Python SDKs."""
import asyncio
import json
import os
from pathlib import Path
import sys


def openhands(prompt):
    from openhands.sdk import Agent, Conversation, LLM, Tool
    from openhands.tools.terminal import TerminalTool
    from openhands.tools.file_editor import FileEditorTool

    model = LLM(model="openai/" + os.environ.get("BENCH_MODEL", "qwen3-coder"), base_url=os.environ["LOCAL_URL"] + "/v1",
                api_key="local", native_tool_calling=True, max_input_tokens=32768,
                max_output_tokens=4096, num_retries=1, temperature=0)
    agent = Agent(llm=model, tools=[Tool(name=TerminalTool.name), Tool(name=FileEditorTool.name)])
    session = Conversation(agent=agent, workspace=os.getcwd(), max_iteration_per_run=60, visualizer=None)
    try:
        session.send_message(prompt)
        session.run()
        print(session.state.execution_status)
        return "finished" in str(session.state.execution_status).lower()
    finally:
        session.close()


async def native(prompt, verifier):
    from kaos import Kaos
    from kaos.harness.session import Session, Permissions, make_backend
    from kaos.harness.workspace import Workspace
    from kaos.cli.harness import get_router

    home = Path(os.environ["KAOS_HOME"])
    config = dict(models=dict(qwen=dict(provider="openai", endpoint=os.environ["LOCAL_URL"] + "/v1",
                                        model_id=os.environ.get("BENCH_MODEL", "qwen3-coder"), max_context=32768, timeout=160)),
                  router=dict(fallback_model="qwen", max_retries=0))
    path = home / "model.yaml"
    path.write_text(json.dumps(config))
    config.update(_path=str(path), harness=dict(verify=verifier))
    db = Kaos(str(home / "state.db"))
    try:
        with Workspace(Path.cwd(), strict=True, network=False) as ws:
            router = get_router(config, "native:qwen")
            assert list(router.models) == ["qwen"]
            router.order = ["qwen"]
            session = Session(db, ws, make_backend("native:qwen", router=router),
                              permissions=Permissions("auto"), learning=True, config=config)
            async with session:
                turn = await session.prompt(prompt)
                print(turn.stop_reason, session.usage_total)
                return turn.stop_reason == "end_turn"
    finally:
        db.close()


if __name__ == "__main__":
    _, harness, prompt, verifier = sys.argv
    ok = openhands(prompt) if harness == "openhands" else asyncio.run(native(prompt, verifier))
    sys.exit(0 if ok else 1)
