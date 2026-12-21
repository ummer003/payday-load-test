#!/usr/bin/env bash
# Linux version of run.ps1 (the Windows file is unchanged). MEASURE-ONLY by default; add -Judge for pass/fail.
# Same option names as run.ps1, e.g.:
#   ./run-linux.sh -Profile check -Flow read-only -Target local03 -UsersFile users-10.local.json
#   ./run-linux.sh -Profile load -Flow mixed -Vus 5 -UsersFile users-10.local.json
# Options: -Profile (required) -Target -Vus -Duration -Flow -UsersFile -BigWorkers -BankRun -RRuns -RSync -BigLock -Judge -Series -NoReport
# (-NoThresholds and -Samples are accepted and do nothing, as in run.ps1)
set -u
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROFILE=""; TARGET="local03"; VUS=0; DURATION=""; FLOW="read-only"; USERS_FILE="users.local.json"
BIGW=0; RRUNS=0; RSYNC=0; BANKRUN=-1; BIGLOCK=0; JUDGE=0; SERIES=0; NOREPORT=0
while [ $# -gt 0 ]; do
  opt="$(printf '%s' "$1" | sed 's/^--*//' | tr 'A-Z' 'a-z')"
  case "$opt" in
    profile) PROFILE="$2"; shift 2;;
    target) TARGET="$2"; shift 2;;
    vus) VUS="$2"; shift 2;;
    duration) DURATION="$2"; shift 2;;
    flow) FLOW="$2"; shift 2;;
    usersfile) USERS_FILE="$2"; shift 2;;
    bigworkers) BIGW="$2"; shift 2;;
    rruns) RRUNS="$2"; shift 2;;
    rsync) RSYNC="$2"; shift 2;;
    bankrun) BANKRUN="$2"; shift 2;;
    biglock) BIGLOCK=1; shift;;
    judge) JUDGE=1; shift;;
    series) SERIES=1; shift;;
    noreport) NOREPORT=1; shift;;
    nothresholds|samples) shift;;
    *) echo "unknown option: $1" >&2; exit 2;;
  esac
done
case "$PROFILE" in check|smoke|load|stress|spike|soak) ;; *) echo "-Profile must be one of: check smoke load stress spike soak" >&2; exit 2;; esac
case "$FLOW" in read-only|admin-browse|payroll-calc|timecard-copy|search|reports|banking|lock-invoice|banking-build|timecard-entry|big-run|r-step|login-only|mixed) ;; *) echo "unknown -Flow $FLOW" >&2; exit 2;; esac
[ -f "$here/data/$USERS_FILE" ] || { echo "data/$USERS_FILE is missing - copy it from the main PC (see data/README.md)" >&2; exit 1; }
K6="$(command -v k6 || true)"; [ -z "$K6" ] && [ -x "$HOME/.local/bin/k6" ] && K6="$HOME/.local/bin/k6"
[ -n "$K6" ] || { echo "k6 not found" >&2; exit 1; }
export K6_BROWSER_EXECUTABLE_PATH="${K6_BROWSER_EXECUTABLE_PATH:-$(command -v google-chrome || command -v google-chrome-stable || true)}"
stamp="$(date +%Y%m%d-%H%M%S)"
out="$here/results/$stamp-$FLOW-$PROFILE-$TARGET"
mkdir -p "$out"
export K6_WEB_DASHBOARD=true K6_WEB_DASHBOARD_EXPORT="$out/report.html" K6_BROWSER_HEADLESS=true
args=(run -e "PROFILE=$PROFILE" -e "TARGET=$TARGET" -e "FLOW=$FLOW" -e "USERS_FILE=$USERS_FILE" -e "OUT_DIR=$out" --summary-export "$out/summary.json")
[ "$JUDGE" = 1 ] || args+=(--no-thresholds)
if [ "$SERIES" = 1 ] || [ "$PROFILE" = soak ]; then args+=(--out "json=$out/series.json.gz"); else args+=(--out "json=$out/samples.json"); fi
[ "$VUS" -gt 0 ] && args+=(-e "VUS=$VUS")
[ -n "$DURATION" ] && args+=(-e "DURATION=$DURATION")
[ "$BIGW" -gt 0 ] && args+=(-e "BIG_WORKERS=$BIGW")
[ "$RRUNS" -gt 0 ] && args+=(-e "R_RUNS=$RRUNS")
[ "$RSYNC" -gt 0 ] && args+=(-e "R_SYNC_S=$RSYNC")
[ "$BANKRUN" -ge 0 ] && args+=(-e "BANK_RUN=$BANKRUN")
[ "$BIGLOCK" = 1 ] && args+=(-e BIG_LOCK=1)
cd "$here"
"$K6" "${args[@]}" main.js; code=$?
# remove leftover Chrome temp profiles of k6
find "${TMPDIR:-/tmp}" -maxdepth 1 -type d -name 'k6browser-data-*' -exec rm -rf {} + 2>/dev/null
echo "k6 dashboard: $out/report.html"
if [ "$NOREPORT" = 0 ]; then python3 "$here/report.py" "$out" || echo "report.py failed: run  python3 report.py $out  later"; fi
exit $code
