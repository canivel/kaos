"""Build identical multi-module test projects for each harness."""

import json
import decisions


def project(tasks, controls, key, area, goal, parts, visible, hidden, fault, repair=None):
    js = parts[0][0].endswith(".mjs")

    def assertions(rows):
        out = []
        for idx, (file, contract, _) in enumerate(parts):
            name = contract.split("(")[0]
            calls = [(args, answer) for target, args, answer in rows if target == idx]
            if not calls:
                continue
            out.append(
                f"import {{{name}}} from './{file}';" if js else f"from {file[:-3]} import {name}"
            )
            for args, answer in calls:
                data = json.dumps if js else repr
                call = f"{name}({','.join(map(data, args))})"
                if js:
                    out.extend(
                        [
                            f"assert.deepEqual({call},{data(answer)});",
                            f"{{const a={data(args)};{name}(...a);assert.deepEqual(a,{data(args)});}}",
                        ]
                    )
                else:
                    out.extend(
                        [
                            f"assert {call}=={answer!r}",
                            f"a={args!r}\n{name}(*a)\nassert a=={args!r}",
                        ]
                    )
        return "\n".join(out)

    decisions.add(
        key,
        area,
        goal + " Do not modify inputs.",
        parts,
        assertions(visible if isinstance(visible, list) else [visible]),
        assertions(hidden),
        fault,
        repair,
        tasks=tasks,
        controls=controls,
    )
