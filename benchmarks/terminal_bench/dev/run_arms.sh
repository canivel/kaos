#!/bin/zsh
# Run the arms of a registered comparison on development tasks, interleaved
# and counterbalanced, cleaning up only the Docker objects each run created.
#
#   zsh run_arms.sh <registration.json> <out-dir> <kaos.yaml | folder of them>
#
# Reads from the registration: tasks, arms ({name: [--ak k=v ...]}), rounds
# (each a list of arm names in the order to run them), concurrency, and
# optionally arm_config ({arm: name}): with a folder as the third argument an
# arm then runs with <folder>/<name>.kaos.yaml, so each model has a config of
# its own and a failed call cannot fall back to another arm's model.
#
# arm_agent ({arm: name}) runs an arm with one of Harbor's own agents in
# place of KAOS (claude-code, say); its flags come from arms as before. Claude
# Code signs in with the token the person saved themselves (`claude
# setup-token`) in an owner-only file: $KAOS_BENCH_CLAUDE_TOKEN_FILE, or
# ~/.config/kaos-bench/claude-token. The file is read into that one command's
# environment and nowhere else: never onto a command line, never into a log.
#
# A cell in which three or more trials ended on a failed model call (a limit
# on the sign-in, usually) stops the run: the cells after it would fail the
# same way. Move that cell's folder aside and start again to rerun it.
set -u
REG=$1; OUT=$2; CFG=$3
REPO=${0:A:h:h:h:h}                       # the checkout this script lives in
export DOCKER_HOST=${DOCKER_HOST:-unix://$HOME/.colima/default/docker.sock}
TOKEN_FILE=${KAOS_BENCH_CLAUDE_TOKEN_FILE:-$HOME/.config/kaos-bench/claude-token}
mkdir -p $OUT
cd $REPO
free_gb() { colima ssh -- df -BG --output=avail /var/lib/docker 2>/dev/null | tail -1 | tr -dc '0-9'; }
cleanup() {
  docker ps -a --format '{{.ID}} {{.Names}}' | grep -E "__[a-zA-Z0-9]{7}(__|-)" | awk '{print $1}' | xargs -r docker rm -fv >/dev/null 2>&1
  docker images -q | sort -u > $OUT/after.txt
  comm -13 $OUT/before.txt $OUT/after.txt | xargs -r docker rmi -f >/dev/null 2>&1   # only images this run pulled
  docker network ls --format '{{.Name}}' | grep -E "__[a-zA-Z0-9]{7}" | xargs -r docker network rm >/dev/null 2>&1
  docker builder prune -f >/dev/null 2>&1
}
docker images -q | sort -u > $OUT/before.txt
TASKS=($(python3 -c "import json,sys; print(' '.join(json.load(open(sys.argv[1]))['tasks']))" $REG))
N=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1])).get('concurrency', 2))" $REG)
DATASET=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['dataset'])" $REG)
args=(); for t in $TASKS; do args+=(-i "terminal-bench/$t"); done
# The plan is read into an array first. Piping it into the loop let the first
# `colima ssh` inside the loop swallow the remaining lines, so only one cell
# ran (2026-12-10); nothing inside the loop may read the loop's input.
cells=("${(@f)$(python3 -c "
import json,sys
reg=json.load(open(sys.argv[1]))
for r, order in enumerate(reg['rounds'], 1):
    for arm in order:
        print(r, arm, (reg.get('arm_config') or {}).get(arm, '-'),
              (reg.get('arm_agent') or {}).get(arm, 'kaos'), ' '.join(reg['arms'][arm]))
" $REG)}")
for cell in $cells; do
  parts=(${=cell}); round=$parts[1]; arm=$parts[2]; agent=$parts[4]; flags=(${parts[5,-1]})
  cfg=$CFG; [[ -d $CFG ]] && cfg=$CFG/$parts[3].kaos.yaml
  if [[ $agent == kaos ]]; then
    [[ -f $cfg ]] || { echo "STOP: no config $cfg for $arm" >> $OUT/progress.txt; exit 1; }
  elif [[ $agent == claude-code ]]; then
    [[ -f $TOKEN_FILE ]] || { echo "STOP: no token file for $arm" >> $OUT/progress.txt; exit 1; }
    [[ $(stat -f %Lp $TOKEN_FILE) == 600 ]] || { echo "STOP: the token file must be owner-only (chmod 600)" >> $OUT/progress.txt; exit 1; }
  fi
  out=$OUT/round$round-$arm
  [[ -d $out ]] && continue                 # a finished or started cell is never rerun
  f=$(free_gb < /dev/null)
  echo "$(date +%H:%M) round $round $arm start, free ${f}G" >> $OUT/progress.txt
  if (( f < 25 )); then echo "STOP: only ${f}G free" >> $OUT/progress.txt; exit 1; fi
  if [[ $agent == kaos ]]; then
    uv run --with harbor harbor run -d $DATASET $args \
      -a kaos.harness.harbor_agent:KaosAgent --ak kaos_config=$cfg --ak memory=off $flags \
      -o $out -n $N > $OUT/log-round$round-$arm.txt 2>&1 < /dev/null
  elif [[ $agent == claude-code ]]; then
    CLAUDE_FORCE_OAUTH=1 CLAUDE_CODE_OAUTH_TOKEN="$(tr -d '[:space:]' < $TOKEN_FILE)" \
      uv run --with harbor harbor run -d $DATASET $args -a $agent $flags \
      -o $out -n $N > $OUT/log-round$round-$arm.txt 2>&1 < /dev/null
  else
    uv run --with harbor harbor run -d $DATASET $args -a $agent $flags \
      -o $out -n $N > $OUT/log-round$round-$arm.txt 2>&1 < /dev/null
  fi
  cleanup < /dev/null
  bad=$(grep -l '"exception_type": "ModelCallError"' $out/*/*__*/result.json 2>/dev/null | wc -l | tr -d ' ')
  if (( bad >= 3 )); then
    echo "$(date +%H:%M) STOP: $bad trials of round $round $arm ended on a failed model call" >> $OUT/progress.txt
    exit 2
  fi
  # another harness that cannot sign in or start fails every trial at once
  bad=$(grep -L '"exception_info": null' $out/*/*__*/result.json 2>/dev/null | xargs -r grep -L 'AgentTimeoutError\|VerifierTimeoutError' 2>/dev/null | wc -l | tr -d ' ')
  if [[ $agent != kaos ]] && (( bad >= 4 )); then
    echo "$(date +%H:%M) STOP: $bad trials of round $round $arm ended on an error" >> $OUT/progress.txt
    exit 2
  fi
done
echo "$(date +%H:%M) DONE" >> $OUT/progress.txt
