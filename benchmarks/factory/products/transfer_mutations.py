"""Replay optional capture on trusted fixtures in a temporary directory, with no model."""

import argparse
import asyncio
import os
import json
import tempfile
import sys
from pathlib import Path
import transfer_dec17
from kaos.harness.factory_inputs import _calls
from kaos.harness.factory import Factory
from kaos import Kaos


async def main(suite=transfer_dec17, *, check_faults=False):
    audit = {}
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["KAOS_HOME"] = tmp + "/home"
        db = Kaos(tmp + "/kaos.db")
        try:
            service = Factory(db, lambda _: None)
            for key, case in suite.TASKS.items():
                root = Path(tmp).resolve() / key
                case.seed(root)
                for k, v in suite.CONTROLS[key][0].items():
                    (root / k).write_text(v)
                name, args, expected = next(c for c in _calls("acceptance.py", case.acceptance) if c)
                (file,) = [f for f, desc in case.files.items() if desc.startswith(name + "(")]
                record = await service.capture_examples(
                    str(root),
                    [dict(file=file, call=name, args=args)],
                    approved=True,
                    strengthen=True,
                )
                assert record["status"] == "pending"
                audit[key] = record["mutation_audit"]
                assert record["examples"][0]["expect"] == expected
                if check_faults:
                    from audit_examples import audit as regrade

                    plan = root / "offline" / "planned.json"
                    plan.parent.mkdir()
                    plan.write_text(json.dumps({"assignments": [{"examples": record["examples"]}]}))
                    audit[key] = dict(
                        mutations=audit[key],
                        tests=record["examples"],
                        audit=await regrade(plan, suite=suite),
                    )
                else:
                    print(key, audit[key], file=sys.stderr)
                assert record["mutation_audit"]["detected"] <= record["mutation_audit"]["attempted"]
        finally:
            db.close()
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", choices=["transfer", "decisions", "branches"], default="transfer")
    parser.add_argument("--check-faults", action="store_true")
    args = parser.parse_args()
    if args.suite == "branches":
        import branches as suite
    elif args.suite == "decisions":
        import decisions as suite
    else:
        suite = transfer_dec17
    asyncio.run(main(suite, check_faults=args.check_faults))
