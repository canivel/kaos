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
    parser.add_argument("arm", choices=["kaos", "local", "claude"])
    parser.add_argument("tasks", type=Path, help="directory containing the three task folders")
    parser.add_argument("output", type=Path, help="private directory for raw Harbor jobs")
    parser.add_argument("--profile", choices=["efficient", "shell", "sampled", "script", "penalty", "direct"], default="efficient")
    parser.add_argument("--round", type=int, choices=[1, 2], default=1)
    args = parser.parse_args()
    if args.arm == "claude" and (args.round != 1 or args.profile != "shell"):
        parser.error("use claude --profile shell for the one shared Claude Code baseline")
    if ((args.profile in ("script", "penalty", "direct") and args.arm != "local")
            or (args.profile == "sampled" and args.arm != "kaos")):
        parser.error("script is the local arm and sampled is the Sonnet arm")
    if args.round == 2 and (args.arm != "kaos" or args.profile not in ("shell", "sampled")):
        parser.error("only Sonnet shell and sampled have a second round")
    name = "loops" if args.profile == "efficient" else args.profile
    plan = json.loads((HERE / f"{name}-2026-12-12.json").read_text())
    model = "qwen" if args.arm == "local" else "claude-sonnet-5-5"
    config = HERE / ("qwen.kaos.yaml" if args.arm == "local" else "efficient.kaos.yaml")
    profile = args.profile
    if profile == "penalty":
        config = HERE / "qwen-penalty.kaos.yaml"
        profile = "script"
    if profile == "direct":
        config = HERE / "qwen-direct.kaos.yaml"
    out = args.output.resolve()
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    for task, budget, tag in zip(plan["tasks"], plan["budgets_seconds"], ["log", "async", "vim"], strict=True):
        source = (args.tasks / task).resolve()
        settings = tomllib.loads((source / "task.toml").read_text())
        if settings["agent"]["timeout_sec"] * 0.4 != budget:
            raise ValueError(f"Unexpected time limit for {task}")
        suffix = {"sampled": "-sample", "script": "-script", "penalty": "-penalty", "direct": "-direct"}.get(args.profile, "")
        job = f"{args.arm}-{tag}{suffix}" + ("-2" if args.round == 2 else "")
        if (out / "jobs" / job).exists():
            raise FileExistsError(job)
        home = out / "homes" / job
        home.mkdir(parents=True)
        env = dict(os.environ, KAOS_HOME=str(home))
        if model == "qwen":
            env["OPENAI_API_KEY"] = "local"
        flags = ["-a", "kaos.harness.harbor_agent:KaosAgent", "--ak", f"kaos_config={config}",
                 "--ak", "memory=off", "--ak", f"profile={profile}", "-m", model,
                 "--ak", f"time_budget_sec={budget}"]
        if profile == "script":
            flags += ["--ak", "max_iterations=6"]
        if profile == "direct":
            flags += ["--ak", "max_iterations=3"]
        if args.arm == "claude":
            if not env.get("CLAUDE_CODE_OAUTH_TOKEN"):
                parser.error("set CLAUDE_CODE_OAUTH_TOKEN for the subscription baseline")
            env["CLAUDE_FORCE_OAUTH"] = "1"
            flags = ["-a", "claude-code", "-m", "anthropic/claude-sonnet-5-5"]
        subprocess.run([
            "uv", "run", "--with", "harbor==0.28.0", "harbor", "run",
            "-p", str(source), "--job-name", job, "-o", str(out / "jobs"),
            "-n", "1", "-r", "0", "--agent-timeout-multiplier", "0.4",
            *flags,
        ], env=env, cwd=HERE.parents[2], check=True, stdin=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
