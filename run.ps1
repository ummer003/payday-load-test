# Runs the PayDay load test and saves an HTML report under results\.
# Examples:
#   .\run.ps1 -Profile check                 # 1 user, 1 pass - proves the setup works
#   .\run.ps1 -Profile load -Vus 15          # normal load with 15 users
#   .\run.ps1 -Profile soak -Duration 4h
param(
  [Parameter(Mandatory = $true)][ValidateSet('check', 'smoke', 'load', 'stress', 'spike', 'soak')][string]$Profile,
  [string]$Target = 'local03',
  [int]$Vus = 0,
  [string]$Duration = '',
  [ValidateSet('read-only', 'payroll-calc', 'timecard-copy', 'search', 'reports', 'banking', 'lock-invoice', 'timecard-entry', 'login-only', 'mixed')][string]$Flow = 'read-only',
  [string]$UsersFile = 'users.local.json',
  [switch]$NoThresholds,   # do not judge pass/fail (used while measuring the baseline)
  [switch]$Samples   # also save every measured sample (samples.json) - needed by baseline.ps1; big for long runs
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
if ($NoThresholds) { $k6Args += '--no-thresholds' }
if ($Samples) { $k6Args += @('--out', "json=$(Join-Path $out 'samples.json')") }
if ($Vus -gt 0) { $k6Args += @('-e', "VUS=$Vus") }
if ($Duration) { $k6Args += @('-e', "DURATION=$Duration") }

Push-Location $here
try { & $k6 @k6Args main.js; $code = $LASTEXITCODE } finally { Pop-Location }
# k6 sometimes cannot delete Chrome's temp profile folders (file still locked); remove them now
Get-ChildItem $env:TEMP -Directory -Filter 'k6browser-data-*' -ErrorAction SilentlyContinue |
  ForEach-Object { try { Remove-Item $_.FullName -Recurse -Force -ErrorAction Stop } catch {} }
Write-Host "Report: $out\report.html"
exit $code
