# Runs the PayDay load test and saves the step times + an HTML report under results\. MEASURE-ONLY by default (add -Judge for pass/fail).
# Examples:
#   .\run.ps1 -Profile check                 # 1 user, 1 pass - proves the setup works
#   .\run.ps1 -Profile load -Vus 15          # normal load with 15 users
#   .\run.ps1 -Profile soak -Duration 4h
param(
  [Parameter(Mandatory = $true)][ValidateSet('check', 'smoke', 'load', 'stress', 'spike', 'soak')][string]$Profile,
  [string]$Target = 'local03',
  [int]$Vus = 0,
  [string]$Duration = '',
  [ValidateSet('read-only', 'admin-browse', 'payroll-calc', 'timecard-copy', 'search', 'reports', 'banking', 'lock-invoice', 'banking-build', 'timecard-entry', 'big-run', 'r-step', 'login-only', 'mixed')][string]$Flow = 'read-only',
  [string]$UsersFile = 'users.local.json',
  [int]$BigWorkers = 0,    # flow big-run: only the big project with this many workers (e.g. 175); 0 = all in data\bigprojects.local.json
  [int]$RRuns = 0,         # flow r-step: how many runs to calculate at once (18 = R1, 24 = R2, 32 = R3); 0 = all projects of 25 workers in the data file
  [int]$RSync = 0,         # flow r-step: seconds after the start when all users click (logins must be done by then; default 60)
  [int]$BankRun = -1,      # flow banking-build: which locked run of data\bankruns.local.json to use (0 = first); each pass uses one up
  [switch]$BigLock,        # flow big-run: lock + invoice + void the big run instead of only calculating (leaves a Voided run + draft invoice per pass: ask first)
  [switch]$Judge,          # OPT-IN pass/fail against config\thresholds.js (exit code 1 on a breach). Default = MEASURE ONLY: every step time is recorded and reported, nothing is judged
  [switch]$NoThresholds,   # kept for old scripts (baseline.ps1): measure-only is now the default, so this does nothing
  [switch]$Samples,  # every measured sample is saved as samples.json BY DEFAULT now (needed for the report); this switch is kept for old scripts
  [switch]$Series,   # samples gzip-compressed (series.json.gz) - used automatically for the soak profile; read with: python hourly.py <result folder>
  [switch]$NoReport  # do not build LOAD-TEST-REPORT.html at the end
)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not (Test-Path (Join-Path $here "data\$UsersFile"))) {
  Write-Error "data\$UsersFile is missing - copy data\users.example.json and fill in the logins."
  exit 1
}
$k6 = (Get-Command k6 -ErrorAction SilentlyContinue).Source
if (-not $k6) { $k6 = Join-Path $env:ProgramFiles 'k6\k6.exe' }  # PATH not refreshed yet in this window
if (-not (Test-Path $k6)) { Write-Error 'k6 not found - install with: winget install k6 --source winget'; exit 1 }
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$out = Join-Path $here "results\$stamp-$Flow-$Profile-$Target"
New-Item -ItemType Directory -Force $out | Out-Null

$env:K6_WEB_DASHBOARD = 'true'
$env:K6_WEB_DASHBOARD_EXPORT = Join-Path $out 'report.html'
$env:K6_BROWSER_HEADLESS = 'true'

$k6Args = @('run', '-e', "PROFILE=$Profile", '-e', "TARGET=$Target", '-e', "FLOW=$Flow", '-e', "USERS_FILE=$UsersFile", '-e', "OUT_DIR=$($out -replace '\\','/')", '--summary-export', (Join-Path $out 'summary.json'))
if (-not $Judge) { $k6Args += '--no-thresholds' }   # measure-only is the default
# every sample is saved: the report is built from them. Long (soak) runs use the compressed file.
if ($Series -or $Profile -eq 'soak') { $k6Args += @('--out', "json=$(Join-Path $out 'series.json.gz')") }
else { $k6Args += @('--out', "json=$(Join-Path $out 'samples.json')") }
if ($Vus -gt 0) { $k6Args += @('-e', "VUS=$Vus") }
if ($Duration) { $k6Args += @('-e', "DURATION=$Duration") }
if ($BigWorkers -gt 0) { $k6Args += @('-e', "BIG_WORKERS=$BigWorkers") }
if ($RRuns -gt 0) { $k6Args += @('-e', "R_RUNS=$RRuns") }
if ($RSync -gt 0) { $k6Args += @('-e', "R_SYNC_S=$RSync") }
if ($BankRun -ge 0) { $k6Args += @('-e', "BANK_RUN=$BankRun") }
if ($BigLock) { $k6Args += @('-e', 'BIG_LOCK=1') }

Push-Location $here
try { & $k6 @k6Args main.js; $code = $LASTEXITCODE } finally { Pop-Location }
# k6 sometimes cannot delete Chrome's temp profile folders (file still locked); remove them now
Get-ChildItem $env:TEMP -Directory -Filter 'k6browser-data-*' -ErrorAction SilentlyContinue |
  ForEach-Object { try { Remove-Item $_.FullName -Recurse -Force -ErrorAction Stop } catch {} }
Write-Host "k6 dashboard: $out\report.html"
if (-not $NoReport) {
  $py = (Get-Command python -ErrorAction SilentlyContinue).Source
  if ($py) { & $py (Join-Path $here 'report.py') $out } else { Write-Host 'python not found: run  python report.py <folder>  later to get LOAD-TEST-REPORT.html' }
}
exit $code
