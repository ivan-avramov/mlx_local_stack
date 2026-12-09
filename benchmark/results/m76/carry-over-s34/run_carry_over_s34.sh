#!/bin/zsh
# S34-P8 carry-over check (spec docs/specs/s34-merge-apc-main.md v1.3). Bound to OLD = 8caecb90e (forks 2e374e05 / 0555b2fe)
# and NEW = exactly the approved merge 64a60315e199a89650fc98cc29761c022921a769 of origin/main 7a153a991 into local main
# (forks d6ed7843 / 1c3a69f5).
#   run_carry_over_s34.sh <old-worktree> <new-worktree>
# Order OLD -> NEW; per arm two lean routers (MLX_VLM_CACHE_SESSION_MAX=1 then =2; APC_* / *SERIAL_TEXT_APC* cleared after .env;
# a fresh worker INFO log per phase via MLX_VLM_LOG_FILE), each `s34_carry_over.py run` + a stop of exactly the processes that
# phase started (never stack_stop.sh / docker); then `compare`. compare = 0 -> the NEW-only runserver.sh smoke (full teardown).
# Exit: compare's status when nonzero (3 differ, 2 roster / arm-check refusal); 0 only when compare = 0 AND the smoke passed.
# Setup / arm failures: 10 refused before any router, 11 :8000 busy, 12 router never bound, 13 run rc 1 (transport),
# 14 run rc 2 (arm check refused), 15 a phase's own processes did not stop / port still bound, 16 smoke failed,
# 17 smoke teardown failed. Logs and the private raw answers: $STACK_WORKDIR/m76/carry-over-s34/run-<utc>-<pid>/.
set -u
setopt pipefail no_unset

HERE=${0:A:h}
R=${HERE:h:h:h:h}
. "${XDG_CONFIG_HOME:-$HOME/.config}/mlx_local_stack/config.sh"
export STACK_WORKDIR
export PATH=$HOME/.orbstack/bin:$PATH   # docker for the runserver.sh smoke (C393 precedent)
clear_apc() {  # the instrument's prefix rule: unset every APC_* and every *SERIAL_TEXT_APC* variable
  local v
  for v in ${(k)parameters}; do
    [[ $v == APC_* || $v == *SERIAL_TEXT_APC* ]] && unset $v
  done
  return 0
}
unset MLX_BENCH_APC MLX_SERVE_CONFIG PYTHONPATH
clear_apc
SCRATCH=$STACK_WORKDIR/m76/carry-over-s34/run-$(date -u +%Y%m%dT%H%M%SZ)-$$   # this run's logs + private raw answers
PRIVATE=$SCRATCH/private
PY=$R/.venv-bench/bin/python
INSTR=$R/benchmark/bench/s34_carry_over.py
REQ=$HERE/requests.json
OLD_SHA_SHORT=8caecb90e
NEW_SHA_FULL=64a60315e199a89650fc98cc29761c022921a769
ORIGIN_SHA_SHORT=7a153a991
OLD_FORKS=(2e374e05 0555b2fe)
NEW_FORKS=(d6ed7843 1c3a69f5)

ts() { date -u +%FT%TZ; }
log() { print -r -- "$(ts) $*" | tee -a "$SCRATCH/runner.log"; }
die() { local rc=$1; shift; log "ABORT rc=$rc: $*"; exit $rc; }

[[ $# -eq 2 ]] || { print -u2 "usage: $0 <old-worktree> <new-worktree>"; exit 10; }
OLD_WT=${1:A}; NEW_WT=${2:A}
mkdir -p "$SCRATCH" "$PRIVATE" || exit 10
[[ -x $PY ]] || die 10 "no bench interpreter at .venv-bench"
[[ -f $REQ ]] || die 10 "requests.json is not frozen yet (run s34_carry_over.py freeze first)"

# ---- requests.json is frozen = committed and unmodified in this repo
git -C "$R" ls-files --error-unmatch "$REQ" >/dev/null 2>&1 || die 10 "requests.json is not committed"
git -C "$R" diff --quiet HEAD -- "$REQ" || die 10 "requests.json differs from its committed version"

# ---- arm identity (facts from git, never declarations)
full() { git -C "$R" rev-parse --verify "$1^{commit}" 2>/dev/null; }
OLD_SHA=$(full $OLD_SHA_SHORT) || die 10 "cannot resolve $OLD_SHA_SHORT"
ORIGIN_SHA=$(full $ORIGIN_SHA_SHORT) || die 10 "cannot resolve $ORIGIN_SHA_SHORT"
head_of() { git -C "$1" rev-parse HEAD 2>/dev/null; }
pin_ok() {  # <worktree> <vlm-prefix> <serve-prefix>: gitlink AND checked-out sha match the expected fork commits
  local w=$1 v=$2 s=$3 gv gs cv cs
  gv=$(git -C "$w" rev-parse HEAD:src/mlx-vlm) || return 1
  gs=$(git -C "$w" rev-parse HEAD:src/mlx-serve) || return 1
  cv=$(git -C "$w/src/mlx-vlm" rev-parse HEAD) || return 1
  cs=$(git -C "$w/src/mlx-serve" rev-parse HEAD) || return 1
  [[ $gv == $v* && $cv == $gv && $gs == $s* && $cs == $gs ]]
}
clean_ok() { [[ -z "$(git -C "$1" status --porcelain --untracked-files=no)" ]]; }

[[ "$(head_of "$OLD_WT")" == "$OLD_SHA" ]] || die 10 "OLD worktree HEAD is not $OLD_SHA_SHORT"
NEW_SHA=$(head_of "$NEW_WT") || die 10 "NEW worktree has no HEAD"
[[ $NEW_SHA == $NEW_SHA_FULL ]] || die 10 "NEW worktree HEAD $NEW_SHA is not the approved merge $NEW_SHA_FULL"
NEW_P1=$(git -C "$NEW_WT" rev-parse --verify "HEAD^1" 2>/dev/null) || die 10 "NEW HEAD has no first parent"
NEW_P2=$(git -C "$NEW_WT" rev-parse --verify "HEAD^2" 2>/dev/null) || die 10 "NEW HEAD is not a merge commit"
[[ $NEW_P2 == $ORIGIN_SHA ]] || die 10 "NEW HEAD's second parent is not origin/main $ORIGIN_SHA_SHORT"
git -C "$NEW_WT" merge-base --is-ancestor "$OLD_SHA" "$NEW_P1" || die 10 "NEW HEAD's first parent does not descend from $OLD_SHA_SHORT"
pin_ok "$OLD_WT" ${OLD_FORKS[1]} ${OLD_FORKS[2]} || die 10 "OLD fork pins / checkouts are not ${OLD_FORKS[*]}"
pin_ok "$NEW_WT" ${NEW_FORKS[1]} ${NEW_FORKS[2]} || die 10 "NEW fork pins / checkouts are not ${NEW_FORKS[*]}"
clean_ok "$OLD_WT" || die 10 "OLD worktree has tracked changes"
clean_ok "$NEW_WT" || die 10 "NEW worktree has tracked changes"
# S34-P19: `.env` is optional (runserver.sh warns, the arm builder links it only when present); loaded when it exists.
for w in "$OLD_WT" "$NEW_WT"; do
  [[ -f $w/benchmark/spikes/m72_13_served_smoke.py ]] || die 10 "$w:t lacks the TQ4 counter reader (benchmark/spikes/m72_13_served_smoke.py)"
done
log "OLD $OLD_SHA ($OLD_WT:t) NEW $NEW_SHA ($NEW_WT:t) parents $NEW_P1 $NEW_P2; requests sha256 $(shasum -a 256 "$REQ" | cut -c1-64)"

# ---- ports / processes (lsof on ports; no process-name patterns in this script's own argv)
listeners() { local n; n=$(lsof -nP -t -iTCP:$1 -sTCP:LISTEN 2>/dev/null | grep -c .); print -r -- $n; }   # non-empty lines, never wc -l
port_free() { [[ "$(listeners $1)" == 0 ]]; }
quiet_ok() { [[ -z "$(pgrep -f '[o]pencode run' 2>/dev/null)" && -z "$(pgrep -f '[s]ession_cache_probe' 2>/dev/null)" ]]; }

start_lean() {  # <worktree> <session-max> <log> <worker-log> <pid-file>: lean router in a subshell; .env loaded THEN the APC
  # opt-ins cleared; the worker's INFO log forced to this phase's fresh file; the launched pid written to <pid-file>
  local w=$1 n=$2 lg=$3 wl=$4 pf=$5 envf
  envf=$w/.env; [[ -f $envf ]] || envf=$R/.env; [[ -f $envf ]] || envf=
  ( cd "$w" || exit 1
    if [[ -n $envf ]]; then set -a; . "$envf" || exit 1; set +a; fi   # S34-P19 (Sol P1): a .env that fails to load aborts
    clear_apc; unset MLX_BENCH_APC
    export MLX_VLM_CACHE_SESSION_MAX=$n MLX_SERVE_CONFIG=$w/main_models.yaml MLX_VLM_LOG_FILE=$wl MLX_VLM_LOG_LEVEL=INFO
    nohup uv run mlx-serve start >"$lg" 2>&1 </dev/null &
    print -r -- $! >"$pf"
  )
}

tree_of() {  # <pid>...: those pids and all their descendants (one ps snapshot)
  local -A kids
  local -a todo seen
  local c p
  ps -ax -o pid= -o ppid= | while read -r c p; do kids[$p]+="$c "; done
  todo=("$@")
  while (( $#todo )); do
    p=${todo[1]}
    todo=("${(@)todo[2,-1]}")
    [[ -n $p ]] || continue
    (( ${seen[(Ie)$p]} )) && continue
    seen+=($p)
    todo+=(${=kids[$p]-})
  done
  print -r -- ${seen[*]}
}

stop_own() {  # <label> <pid>...: TERM exactly the processes this phase started (launcher, router, descendants), KILL survivors,
  # then :8000 / :8091 free. Never stack_stop.sh or docker: other services on the box are not this phase's to stop.
  local lb=$1 p i=0 left
  shift
  local -a own
  own=($(tree_of "$@"))
  log "$lb: stopping own pids ${own[*]}"
  for p in $own; do kill -TERM $p 2>/dev/null; done
  while (( i < 60 )); do
    left=0
    for p in $own; do kill -0 $p 2>/dev/null && left=1; done
    (( left )) || break
    (( i += 1 ))
    sleep 1
  done
  for p in $own; do kill -0 $p 2>/dev/null && { log "$lb: pid $p survived TERM; KILL"; kill -KILL $p 2>/dev/null; }; done
  sleep 1
  for p in $own; do kill -0 $p 2>/dev/null && { log "$lb: pid $p still alive"; return 1; }; done
  for p in 8000 8091; do port_free $p || { log "$lb: :$p still bound after its own processes stopped"; return 1; }; done
  return 0
}

stop_verified() {  # <worktree> <label> <port>...: stack_stop.sh, then every named port free (the smoke's full stack only)
  local w=$1 lb=$2 src p
  shift 2
  "$w/scripts/stack_stop.sh" >"$SCRATCH/$lb.stop.log" 2>&1
  src=$?
  log "$lb: stop rc=$src ($(tail -1 "$SCRATCH/$lb.stop.log"))"
  [[ $src -eq 0 ]] || return 1
  for p in "$@"; do port_free $p || { log "$lb: :$p still bound after stop"; return 1; }; done
  return 0
}

run_arm() {  # <label> <worktree>
  local lb=$1 w=$2 ph n rc out wl pf lpid rpid
  out=$HERE/$lb.json
  [[ ! -e $out ]] || die 10 "$out exists (a recorded arm is never overwritten)"
  for ph n in max1 1 max2 2; do
    port_free 8000 || die 11 "$lb/$ph: :8000 busy before start"
    port_free 8091 || die 11 "$lb/$ph: worker port busy before start"
    quiet_ok || die 11 "$lb/$ph: an opencode / session probe process is alive"
    wl=$SCRATCH/$lb.$ph.worker.log
    pf=$SCRATCH/$lb.$ph.launch.pid
    [[ ! -e $wl ]] || die 10 "$lb/$ph: worker log $wl exists (each phase needs a fresh one)"
    log "$lb/$ph: start lean router (MLX_VLM_CACHE_SESSION_MAX=$n, worker log ${wl:t})"
    start_lean "$w" $n "$SCRATCH/$lb.$ph.router.log" "$wl" "$pf" || die 12 "$lb/$ph: lean router launch failed (.env did not load)"
    lpid=$(<"$pf") || die 12 "$lb/$ph: launcher pid not recorded"
    local i=0
    while port_free 8000; do
      (( i += 1 ))
      (( i > 120 )) && break
      sleep 5
    done
    port_free 8000 && { stop_own "$lb.$ph" $lpid; die 12 "$lb/$ph: router never bound :8000"; }
    [[ "$(listeners 8000)" == 1 ]] || { stop_own "$lb.$ph" $lpid; die 12 "$lb/$ph: :8000 has more than one listener"; }
    rpid=$(lsof -nP -t -iTCP:8000 -sTCP:LISTEN 2>/dev/null)
    log "$lb/$ph: :8000 owner $rpid (launcher $lpid)"
    (cd "$R/benchmark" && env -u CLAUDE_CODE_CHILD_NOTES_DIR "$PY" "$INSTR" run --requests "$REQ" --arm-worktree "$w" \
        --registry "$w/main_models.yaml" --phase $ph --out "$out" --worker-log "$wl" --private-dir "$PRIVATE" \
        >"$SCRATCH/$lb.$ph.instrument.log" 2>&1)
    rc=$?
    log "$lb/$ph: run rc=$rc ($(tail -1 "$SCRATCH/$lb.$ph.instrument.log"))"
    stop_own "$lb.$ph" $lpid $rpid || die 15 "$lb/$ph: stop of the phase's own processes failed"
    [[ $rc -eq 0 ]] && continue
    [[ $rc -eq 1 ]] && die 13 "$lb/$ph: transport failure"
    die 14 "$lb/$ph: arm check refused (rc $rc)"
  done
}

run_arm old "$OLD_WT"
run_arm new "$NEW_WT"

(cd "$R/benchmark" && env -u CLAUDE_CODE_CHILD_NOTES_DIR "$PY" "$INSTR" compare "$HERE/old.json" "$HERE/new.json" \
    --requests "$REQ" >"$HERE/compare.txt" 2>&1)
crc=$?
log "compare rc=$crc ($(tail -1 "$HERE/compare.txt"))"
[[ $crc -eq 0 ]] || exit $crc

# ---- NEW only: one bounded daily-path smoke through runserver.sh (APC off), teardown verified
port_free 8000 && port_free 8092 || die 16 "smoke: :8000 / :8092 busy before runserver.sh"
log "smoke: runserver.sh in $NEW_WT:t"
(cd "$NEW_WT" && clear_apc && nohup bash ./runserver.sh >"$SCRATCH/smoke.runserver.log" 2>&1 </dev/null &)
(cd "$R/benchmark" && env -u CLAUDE_CODE_CHILD_NOTES_DIR "$PY" "$INSTR" smoke --worktree "$NEW_WT" \
    --out "$HERE/smoke.json" >"$SCRATCH/smoke.instrument.log" 2>&1)
src=$?
log "smoke: rc=$src ($(tail -1 "$SCRATCH/smoke.instrument.log"))"
stop_verified "$NEW_WT" smoke 8000 8091 8092 || die 17 "smoke: teardown failed (stack_stop.sh / ports)"
[[ $src -eq 0 ]] || die 16 "smoke failed (rc $src)"
log "DONE: carry-over output-identical; smoke pass"
exit 0
