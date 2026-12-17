import asyncio
import os
import json
import tempfile
import sys
from pathlib import Path
from transfer_dec17 import TASKS, CONTROLS
from kaos.harness.factory_inputs import _calls
from kaos.harness.factory import Factory
from kaos import Kaos


async def main():
    audit = {}
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["KAOS_HOME"] = tmp + "/home"
        db = Kaos(tmp + "/kaos.db")
        try:
            service = Factory(db, lambda _: None)
            for key, case in TASKS.items():
                root = Path(tmp).resolve() / key
                case.seed(root)
                for k, v in CONTROLS[key][0].items():
                    (root / k).write_text(v)
                name, args, _ = next(c for c in _calls("acceptance.py", case.acceptance) if c)
                (file,) = [f for f, desc in case.files.items() if desc.startswith(name + "(")]
                record = await service.capture_examples(
                    str(root),
                    [dict(file=file, call=name, args=args)],
                    approved=True,
                    strengthen=True,
                )
                assert record["status"] == "pending"
                audit[key] = record["mutation_audit"]
                print(key, audit[key], file=sys.stderr)
                assert record["mutation_audit"]["detected"] <= record["mutation_audit"]["attempted"]
        finally:
            db.close()
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
