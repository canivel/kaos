#!/bin/sh
set -eu
mkdir -p "$RUN/slots"
exec llama-server -m "$MODEL" --host 127.0.0.1 --port 19518 -np 1 -c 32768 \
  --log-verbosity 4 --temp 0 --seed 42 --jinja --metrics --slots --cache-ram 0 --no-webui \
  --alias "${BENCH_MODEL:-qwen3-coder}" --slot-save-path "$RUN/slots" --reasoning off > "$RUN/server.log" 2>&1
