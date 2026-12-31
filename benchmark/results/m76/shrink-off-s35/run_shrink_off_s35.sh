#!/bin/zsh
# S35-P2 carry-over check for a one-field registry arm (spec docs/specs/s35-shrink-off-carry-over.md v1.2).
#   run_shrink_off_s35.sh <old-worktree> <new-worktree>
# OLD = main (V cache_session_shrink true); NEW = its single-parent child changing only that field to false.
# Order: (1) one-field proof from git facts (prove-arms) -> OLD max1, max2 -> NEW max1, max2 (lean routers, APC_* /
# *SERIAL_TEXT_APC* cleared after .env, a fresh worker INFO log per phase, S34's exact requests.json by pinned sha256) ->
# compare (profile shrink-off-s35) -> NEW-only capacity run (lean router at MLX_VLM_CACHE_SESSION_MAX=2, frozen capacity.json)
# -> NEW-only runserver.sh smoke (full teardown). Lean phases stop only the processes they started.
# Exit: compare's status when nonzero (3 differ, 2 refusal); 0 only when compare = 0, capacity passed and the smoke passed.
# 10 refused before any router (main unresolved, proof (OLD != main), pins, fixtures, records present, the two arms'
# .env differ), 11 :8000 busy, 12 router never bound, 13 run /
# capacity rc 1 (transport), 14 run / capacity rc 2 (arm check refused), 15 a phase's own processes did not stop / port still
# bound, 16 smoke failed, 17 smoke teardown failed, 18 capacity inconclusive (its record written; the identity verdict
# stands; the smoke still ran and passed). Logs: $STACK_WORKDIR/m76/shrink-off-s35/run-<utc>-<pid>/.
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
SCRATCH=$STACK_WORKDIR/m76/shrink-off-s35/run-$(date -u +%Y%m%dT%H%M%SZ)-$$   # this run's logs + private raw answers
PRIVATE=$SCRATCH/private
PY=$R/.venv-bench/bin/python
INSTR=$R/benchmark/bench/s34_carry_over.py
S34=$R/benchmark/results/m76/carry-over-s34
REQ=$S34/requests.json                 # S34's exact fixtures (read only; the S34 record directory is never written)
REQ_SHA256=7833f1d91878d749a83ef0c1ca40afd51213a1080f11a54a70b154cc1b1f9c36
LAYER_REF=$S34/new.json                # S34's per-retire-group shrink line counts for V on main's forks (read only)
CAP=$HERE/capacity.json
PROFILE=shrink-off-s35

ts() { date -u +%FT%TZ; }
log() { print -r -- "$(ts) $*" | tee -a "$SCRATCH/runner.log"; }
die() { local rc=$1; shift; log "ABORT rc=$rc: $*"; exit $rc; }

[[ $# -eq 2 ]] || { print -u2 "usage: $0 <old-worktree> <new-worktree>"; exit 10; }
OLD_WT=${1:A}; NEW_WT=${2:A}
mkdir -p "$SCRATCH" "$PRIVATE" || exit 10
[[ -x $PY ]] || die 10 "no bench interpreter at .venv-bench"
# the stack repository's main, resolved ONCE before anything starts; OLD's HEAD must equal it (prove-arms records it)
MAIN_SHA=$(git -C "$R" rev-parse --verify 'refs/heads/main^{commit}') || die 10 "cannot resolve the stack repository's main"
[[ ${#MAIN_SHA} -eq 40 && $MAIN_SHA != *[^0-9a-f]* ]] || die 10 "main resolved to '$MAIN_SHA', not a 40-hex sha"
log "main $MAIN_SHA"

# ---- frozen inputs = committed and unmodified in this repo; S34's fixtures by their pinned sha256
committed_ok() { git -C "$R" ls-files --error-unmatch "$1" >/dev/null 2>&1 && git -C "$R" diff --quiet HEAD -- "$1"; }
for f in "$REQ" "$LAYER_REF" "$CAP"; do
  [[ -f $f ]] || die 10 "${f:t} is missing (capacity.json: run s34_carry_over.py freeze-capacity and commit it first)"
  committed_ok "$f" || die 10 "${f:t} is not committed or differs from its committed version"
done
got=$(shasum -a 256 "$REQ" | cut -c1-64) || die 10 "cannot hash requests.json"
[[ $got == $REQ_SHA256 ]] || die 10 "requests.json sha256 $got is not the pinned $REQ_SHA256"

# ---- the record files are never overwritten
for f in proof.json old.json new.json compare.txt capacity-result.json smoke.json; do
  [[ ! -e $HERE/$f ]] || die 10 "$HERE/$f exists (a recorded file is never overwritten)"
done

# ---- one-field arm proof (git facts, before any router)
(cd "$R/benchmark" && env -u CLAUDE_CODE_CHILD_NOTES_DIR "$PY" "$INSTR" prove-arms --old-worktree "$OLD_WT" \
    --new-worktree "$NEW_WT" --main-sha "$MAIN_SHA" --out "$HERE/proof.json" >"$SCRATCH/proof.instrument.log" 2>&1)
prc=$?
log "proof: rc=$prc ($(tail -1 "$SCRATCH/proof.instrument.log"))"
[[ $prc -eq 0 ]] || die 10 "one-field arm proof refused (rc $prc)"
for w in "$OLD_WT" "$NEW_WT"; do
  [[ -f $w/benchmark/spikes/m72_13_served_smoke.py ]] || die 10 "$w:t lacks the TQ4 counter reader (benchmark/spikes/m72_13_served_smoke.py)"
done
log "OLD $(git -C "$OLD_WT" rev-parse HEAD) ($OLD_WT:t) NEW $(git -C "$NEW_WT" rev-parse HEAD) ($NEW_WT:t); requests sha256 $REQ_SHA256"

# ---- one deployed environment: both arms resolve the same .env (both absent, or byte-identical); contents never logged
env_of() { local f=$1/.env; [[ -f $f ]] || f=$R/.env; [[ -f $f ]] || f=; print -r -- "$f"; }   # start_lean's rule
OLD_ENV=$(env_of "$OLD_WT"); NEW_ENV=$(env_of "$NEW_WT")
if [[ -z $OLD_ENV && -z $NEW_ENV ]]; then
  log ".env: absent on both arms"
elif [[ -n $OLD_ENV && -n $NEW_ENV ]] && cmp -s "$OLD_ENV" "$NEW_ENV"; then
  log ".env: byte-identical on both arms"
else
  die 10 "the two arms resolve different .env files (old ${${OLD_ENV:+present}:-absent}, new ${${NEW_ENV:+present}:-absent}; need both absent or byte-identical)"
fi

# ---- ports / processes (lsof on ports; no process-name patterns in this script's own argv)
listeners() { local n; n=$(lsof -nP -t -iTCP:$1 -sTCP:LISTEN 2>/dev/null | grep -c .); print -r -- $n; }   # non-empty lines, never wc -l
port_free() { [[ "$(listeners $1)" == 0 ]]; }
quiet_ok() { [[ -z "$(pgrep -f '[o]pencode run' 2>/dev/null)" && -z "$(pgrep -f '[s]ession_cache_probe' 2>/dev/null)" ]]; }

start_lean() {  # <worktree> <session-max> <log> <worker-log> <pid-file>: lean router in a subshell; .env loaded THEN the APC
  # opt-ins cleared; the worker's INFO log forced to this phase's fresh file; the launched pid written to <pid-file>
  local w=$1 n=$2 lg=$3 wl=$4 pf=$5 envf
  envf=$(env_of "$w")
  ( cd "$w" || exit 1
    if [[ -n $envf ]]; then set -a; . "$envf" || exit 1; set +a; fi   # a .env that fails to load aborts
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

LPID= RPID=
lean_up() {  # <label> <worktree> <session-max> <worker-log>: start a lean router and wait for its :8000 ownership
  local lb=$1 w=$2 n=$3 wl=$4 pf i=0
  port_free 8000 || die 11 "$lb: :8000 busy before start"
  port_free 8091 || die 11 "$lb: worker port busy before start"
  quiet_ok || die 11 "$lb: an opencode / session probe process is alive"
  pf=$SCRATCH/$lb.launch.pid
  [[ ! -e $wl ]] || die 10 "$lb: worker log $wl exists (each phase needs a fresh one)"
  log "$lb: start lean router (MLX_VLM_CACHE_SESSION_MAX=$n, worker log ${wl:t})"
  start_lean "$w" $n "$SCRATCH/$lb.router.log" "$wl" "$pf" || die 12 "$lb: lean router launch failed (.env did not load)"
  LPID=$(<"$pf") || die 12 "$lb: launcher pid not recorded"
  while port_free 8000; do
    (( i += 1 ))
    (( i > 120 )) && break
    sleep 5
  done
  port_free 8000 && { stop_own "$lb" $LPID; die 12 "$lb: router never bound :8000"; }
  [[ "$(listeners 8000)" == 1 ]] || { stop_own "$lb" $LPID; die 12 "$lb: :8000 has more than one listener"; }
  RPID=$(lsof -nP -t -iTCP:8000 -sTCP:LISTEN 2>/dev/null)
  log "$lb: :8000 owner $RPID (launcher $LPID)"
}

run_arm() {  # <label> <worktree>
  local lb=$1 w=$2 ph n rc out wl
  out=$HERE/$lb.json
  for ph n in max1 1 max2 2; do
    wl=$SCRATCH/$lb.$ph.worker.log
    lean_up "$lb.$ph" "$w" $n "$wl"
    (cd "$R/benchmark" && env -u CLAUDE_CODE_CHILD_NOTES_DIR "$PY" "$INSTR" run --requests "$REQ" --arm-worktree "$w" \
        --registry "$w/main_models.yaml" --phase $ph --out "$out" --worker-log "$wl" --private-dir "$PRIVATE" \
        --profile $PROFILE --requests-sha256 $REQ_SHA256 --layer-lines-from "$LAYER_REF" \
        >"$SCRATCH/$lb.$ph.instrument.log" 2>&1)
    rc=$?
    log "$lb/$ph: run rc=$rc ($(tail -1 "$SCRATCH/$lb.$ph.instrument.log"))"
    stop_own "$lb.$ph" $LPID $RPID || die 15 "$lb/$ph: stop of the phase's own processes failed"
    [[ $rc -eq 0 ]] && continue
    [[ $rc -eq 1 ]] && die 13 "$lb/$ph: transport failure"
    die 14 "$lb/$ph: arm check refused (rc $rc)"
  done
}

run_arm old "$OLD_WT"
run_arm new "$NEW_WT"

(cd "$R/benchmark" && env -u CLAUDE_CODE_CHILD_NOTES_DIR "$PY" "$INSTR" compare "$HERE/old.json" "$HERE/new.json" \
    --requests "$REQ" --profile $PROFILE --requests-sha256 $REQ_SHA256 --proof "$HERE/proof.json" >"$HERE/compare.txt" 2>&1)
crc=$?
log "compare rc=$crc ($(tail -1 "$HERE/compare.txt"))"
[[ $crc -eq 0 ]] || exit $crc

# ---- NEW only: capacity (recorded, never gated; an inconclusive record keeps the identity verdict)
wl=$SCRATCH/new.capacity.worker.log
lean_up new.capacity "$NEW_WT" 2 "$wl"
(cd "$R/benchmark" && env -u CLAUDE_CODE_CHILD_NOTES_DIR "$PY" "$INSTR" capacity --capacity "$CAP" --arm-worktree "$NEW_WT" \
    --registry "$NEW_WT/main_models.yaml" --worker-log "$wl" --out "$HERE/capacity-result.json" \
    >"$SCRATCH/new.capacity.instrument.log" 2>&1)
caprc=$?
log "capacity: rc=$caprc ($(tail -1 "$SCRATCH/new.capacity.instrument.log"))"
stop_own new.capacity $LPID $RPID || die 15 "capacity: stop of its own processes failed"
case $caprc in
  0) CAP_EXIT=0 ;;
  4) CAP_EXIT=18; log "capacity inconclusive (recorded in capacity-result.json); the identity verdict stands" ;;
  1) die 13 "capacity: rc 1 (unexpected: a started attempt records inconclusive, rc 4)" ;;
  *) die 14 "capacity: arm check refused (rc $caprc)" ;;
esac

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
(( CAP_EXIT == 0 )) || die $CAP_EXIT "carry-over output-identical; smoke pass; capacity inconclusive"
log "DONE: carry-over output-identical (cache_session_shrink on -> off); capacity recorded; smoke pass"
exit 0
