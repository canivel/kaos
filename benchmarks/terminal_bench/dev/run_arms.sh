#!/bin/zsh
# Run the arms of a registered comparison on development tasks, interleaved
# and counterbalanced, cleaning up only the Docker objects each run created.
#
#   zsh run_arms.sh <registration.json> <out-dir> <kaos.yaml>
#
# Reads from the registration: tasks, arms ({name: [--ak k=v ...]}), rounds
# (each a list of arm names in the order to run them), concurrency.
set -u
REG=$1; OUT=$2; CFG=$3
REPO=${0:A:h:h:h:h}                       # the checkout this script lives in
export DOCKER_HOST=${DOCKER_HOST:-unix://$HOME/.colima/default/docker.sock}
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
python3 -c "
import json,sys
reg=json.load(open(sys.argv[1]))
for r, order in enumerate(reg['rounds'], 1):
    for arm in order:
        print(r, arm, ' '.join(reg['arms'][arm]))
" $REG | while read round arm flags; do
  out=$OUT/round$round-$arm
  [[ -d $out ]] && continue                 # a finished or started cell is never rerun
  f=$(free_gb)
  echo "$(date +%H:%M) round $round $arm start, free ${f}G" >> $OUT/progress.txt
  if (( f < 25 )); then echo "STOP: only ${f}G free" >> $OUT/progress.txt; exit 1; fi
  uv run --with harbor harbor run -d $DATASET $args \
    -a kaos.harness.harbor_agent:KaosAgent --ak kaos_config=$CFG --ak memory=off ${=flags} \
    -o $out -n $N > $OUT/log-round$round-$arm.txt 2>&1 < /dev/null
  cleanup
done
echo "$(date +%H:%M) DONE" >> $OUT/progress.txt
