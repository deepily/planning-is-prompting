#!/usr/bin/env bash
# Tests for context-pressure-tick.sh — the checks that were run by hand on 2026-08-13 and are
# committed here so they run again (Mr Radio's ask: a check you ran once is not a test).
#
# Each case pins the sensor to a synthetic payload via CONTEXT_PRESSURE_URL and asserts the EXIT
# CODE, because the exit code is the only thing cron reads. The three failure modes must stay
# distinguishable from each other and from success:
#
#     0  a non-empty roster was read          (whatever it said)
#     1  the sensor could not be read at all
#     2  the sensor answered with ZERO personas while seats are live, or tmux could not be asked
#        (zero personas AND tmux confirming no live seat is a truly empty fleet: exit 0)
#
# Run: bash workflow/scripts/test_context_pressure_tick.sh
set -uo pipefail

HERE="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
TICK="$HERE/context-pressure-tick.sh"
TMP="$( mktemp -d )"
trap 'rm -rf "$TMP"' EXIT

# ISOLATION: an over-budget payload makes the tick DM the seat, its manager and the operator through
# the live API at API_BASE (:7999) and write the resend ledger under $HOME. Those sends are real even
# when drill-labelled, and when they fail the tick exits 3 -- which is what made three cases here
# red. Delivery is OFF and the ledger is a throwaway, so this test never DMs or notifies anyone.
export CONTEXT_TICK_DELIVER=0
export CONTEXT_TICK_STATE="$TMP/tick-state.json"
export CONTEXT_TICK_API_BASE="http://127.0.0.1:9"      # discard port: any stray send cannot reach the fleet

pass=0
fail=0

check() {                       # check <name> <expected-exit> <url>
    local name="$1" want="$2" url="$3" got
    CONTEXT_PRESSURE_URL="$url" bash "$TICK" >/dev/null 2>&1
    got=$?
    if [[ "$got" == "$want" ]]; then
        printf '  PASS  %-46s exit %s\n' "$name" "$got"; (( pass++ ))
    else
        printf '  FAIL  %-46s exit %s, wanted %s\n' "$name" "$got" "$want"; (( fail++ ))
    fi
}

cat > "$TMP/healthy.json" <<'EOF'
{"personas": {"alpha": {"consumption_pct_of_window": 12.5, "status": "within_budget", "liveness": "ACTIVE"}}}
EOF

cat > "$TMP/over.json" <<'EOF'
{"personas": {"alpha": {"consumption_pct_of_window": 71.4, "status": "over_budget", "liveness": "ACTIVE"}}}
EOF

cat > "$TMP/null_pct.json" <<'EOF'
{"personas": {"idle": {"consumption_pct_of_window": null, "status": "unknown", "liveness": "IDLE"},
              "busy": {"consumption_pct_of_window": 71.4, "status": "over_budget", "liveness": "ACTIVE"}}}
EOF

cat > "$TMP/empty.json"      <<'EOF'
{"personas": {}}
EOF

cat > "$TMP/no_key.json"     <<'EOF'
{"generated_at": "2026-08-13T00:00:00Z"}
EOF

# FAKE TMUX. An empty roster is checked against tmux before it alarms, so the empty cases must pin
# what tmux answers; otherwise they pass or fail depending on whichever seats happen to be live.
fake_tmux() {                   # fake_tmux <name> <exit-code> <stdout> <stderr>
    printf '#!/usr/bin/env bash\nprintf "%%b" "%s"\nprintf "%%b" "%s" >&2\nexit %s\n' "$3" "$4" "$2" > "$TMP/$1"
    chmod +x "$TMP/$1"
}
fake_tmux tmux-seats     0 'cc-tmux-session-aaaa\\n_keepalive\\n' ''
fake_tmux tmux-noseats   0 '_keepalive\\n'                         ''
fake_tmux tmux-noserver  1 ''  'no server running on /tmp/tmux-1001/default\\n'
fake_tmux tmux-nosocket  1 ''  'error connecting to /tmp/tmux-1721846087/default (No such file or directory)\\n'   # verbatim, test VM 2026-12-05
fake_tmux tmux-broken    1 ''  'error connecting to /tmp/tmux-1001/default (Permission denied)\\n'
export CONTEXT_TICK_TMUX_BIN="$TMP/tmux-seats"          # default for every case: seats ARE live

echo "=== context-pressure-tick.sh"
check "healthy roster"                      0 "file://$TMP/healthy.json"
check "someone over budget is still exit 0" 0 "file://$TMP/over.json"
check "null pct does not abort the loop"    0 "file://$TMP/null_pct.json"
check "EMPTY roster is loud"                2 "file://$TMP/empty.json"
check "missing personas key is loud"        2 "file://$TMP/no_key.json"
check "unreadable sensor"                   1 "file://$TMP/does-not-exist.json"

# An empty roster is the TRUTH when tmux confirms no cc-* seat is live (lights-out, 2026-12-01),
# and still loud when tmux cannot be asked: "I could not look" never counts as zero.
CONTEXT_TICK_TMUX_BIN="$TMP/tmux-noseats"  check "empty roster, no live seats is quiet"  0 "file://$TMP/empty.json"
CONTEXT_TICK_TMUX_BIN="$TMP/tmux-noserver" check "empty roster, no tmux server is quiet" 0 "file://$TMP/empty.json"
CONTEXT_TICK_TMUX_BIN="$TMP/tmux-nosocket" check "empty roster, no tmux socket is quiet" 0 "file://$TMP/empty.json"
CONTEXT_TICK_TMUX_BIN="$TMP/tmux-broken"   check "empty roster, tmux unaskable is loud"  2 "file://$TMP/empty.json"
CONTEXT_TICK_TMUX_BIN="$TMP/no-such-tmux"  check "empty roster, tmux missing is loud"    2 "file://$TMP/empty.json"

# The null case must also still PRINT the seat it could not judge — a monitor that drops the row
# it cannot read is the monitor that lies. Assert the content, not just the exit code.
if CONTEXT_PRESSURE_URL="file://$TMP/null_pct.json" bash "$TICK" 2>/dev/null | grep -q "idle"; then
    printf '  PASS  %-46s\n' "null seat is still listed"; (( pass++ ))
else
    printf '  FAIL  %-46s\n' "null seat is still listed"; (( fail++ ))
fi

# A bounce must NOT alarm, but a dead sensor must — so the retry has to be real, and it has to be
# bounded. Assert both: the unreadable case still exits 1, and it takes longer than one attempt
# would (proving the retry ran) while staying under a tick interval (proving it is bounded).
start=$( date +%s )
CONTEXT_PRESSURE_URL="file://$TMP/still-missing.json" bash "$TICK" >/dev/null 2>&1
rc=$?
elapsed=$(( $( date +%s ) - start ))
if [[ "$rc" == 1 && "$elapsed" -ge 15 && "$elapsed" -lt 120 ]]; then
    printf '  PASS  %-46s exit %s after %ss\n' "retry runs, stays bounded" "$rc" "$elapsed"; (( pass++ ))
else
    printf '  FAIL  %-46s exit %s after %ss (want exit 1 in 15-120s)\n' "retry runs, stays bounded" "$rc" "$elapsed"; (( fail++ ))
fi

echo "--- $pass passed, $fail failed"
[[ "$fail" == 0 ]]
