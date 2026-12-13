"""Repeat the three development tasks on a configured Docker/Harbor host."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tomllib

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["kaos", "local"])
    parser.add_argument("tasks", type=Path, help="directory containing the three task folders")
    parser.add_argument("output", type=Path, help="private directory for raw Harbor jobs")
    args = parser.parse_args()
    plan = json.loads((HERE / "loops-2026-12-12.json").read_text())
    model = "qwen" if args.arm == "local" else "claude-sonnet-5-5"
    config = HERE / ("qwen.kaos.yaml" if args.arm == "local" else "efficient.kaos.yaml")
    out = args.output.resolve()
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    for task, budget, tag in zip(plan["tasks"], plan["budgets_seconds"], ["log", "async", "vim"], strict=True):
        source = (args.tasks / task).resolve()
        settings = tomllib.loads((source / "task.toml").read_text())
        if settings["agent"]["timeout_sec"] * 0.4 != budget:
            raise ValueError(f"Unexpected time limit for {task}")
        job = f"{args.arm}-{tag}"
        if (out / "jobs" / job).exists():
            raise FileExistsError(job)
        home = out / "homes" / job
        home.mkdir(parents=True)
        env = dict(os.environ, KAOS_HOME=str(home))
        if model == "qwen":
            env["OPENAI_API_KEY"] = "local"
        subprocess.run([
            "uv", "run", "--with", "harbor==0.28.0", "harbor", "run",
            "-p", str(source), "--job-name", job, "-o", str(out / "jobs"),
            "-n", "1", "-r", "0", "--agent-timeout-multiplier", "0.4",
            "-a", "kaos.harness.harbor_agent:KaosAgent", "--ak", f"kaos_config={config}",
            "--ak", "memory=off", "--ak", "profile=efficient", "-m", model,
            "--ak", f"time_budget_sec={budget}",
        ], env=env, cwd=HERE.parents[2], check=True, stdin=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
