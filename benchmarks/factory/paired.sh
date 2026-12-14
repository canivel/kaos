#!/bin/sh
# Run from the repository root with the Kaos virtual environment on PATH.
set -eu
: "${LOCAL_URL:?Start the local MLX server first}"
: "${RUN:?Set RUN to a new results directory outside your project}"
mkdir "$RUN"
RUN=$(cd "$RUN" && pwd)
mkdir "$RUN/base"
git archive bb3e183090a495c08888028f12d6af30f168c368 kaos | tar -x -C "$RUN/base"
export OPENAI_API_KEY=local
for arm in native factory; do
    if [ "$arm" = native ]; then
        export PYTHONPATH="$RUN/base"
        order="uploads billing routing scheduling queue inventory"
    else
        export PYTHONPATH="$PWD"
        order="inventory queue scheduling routing billing uploads"
    fi
    for task in $order; do
        base="$RUN/$arm-$task"
        export KAOS_HOME="$base/home"
        python benchmarks/factory/run.py "$arm" "$task" > "$base.json"
        cat "$base.json"
        python benchmarks/factory/replay.py "$task" > "$base.probe"
    done
done
python benchmarks/factory/report.py "$RUN" > "$RUN/results.json"
