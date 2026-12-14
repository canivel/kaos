#!/bin/sh
set -eu
: "${RUN:?Set RUN to a new folder outside the project}"
: "${LOCAL_URL:?Start the local MLX server first}"
export KAOS_FACTORY_EXPANDED=1 OPENAI_API_KEY=local
arm=$1
if [ "$arm" = native ]; then
    mkdir -p "$RUN/base"
    git archive bb3e183090a495c08888028f12d6af30f168c368 kaos | tar -x -C "$RUN/base"
    export PYTHONPATH="$RUN/base"
elif [ "$arm" = factory ]; then
    export PYTHONPATH="$PWD"
else exit 1; fi
one() {
    task=$1
    base="$RUN/$arm-$task"
    export KAOS_HOME="$base/home"
    python benchmarks/factory/run.py "$arm" "$task" > "$base.json" 2>"$base.log"
    cat "$base.json"
    python benchmarks/factory/replay.py "$task" > "$base.probe"
}
for group in "inventory queue scheduling routing" "billing uploads pagination search" "orders calendar telemetry backoff" "reports storage text streams";do
    pids=""
    for name in $group;do one "$name" & pids="$pids $!";done
    for pid in $pids;do wait "$pid";done
done
