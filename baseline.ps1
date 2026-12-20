# Measures the 1-USER BASELINE: runs every flow alone, several times, one after the other (quiet system), saves every
# sample, then baseline.py turns the samples into data\baseline.local.json (used by config\thresholds.js).
# Takes about 40 minutes. SAVES DATA: lock-invoice leaves a Voided run + draft invoice per pass; report runs expire by themselves.
#   .\baseline.ps1                       # all flows, 3 passes each (lock-invoice 2)
#   .\baseline.ps1 -Flows search,banking -Repeats 2
#   .\baseline.ps1 -Target local03
param(
  [string]$Target = 'local03',
  [string[]]$Flows = @('read-only', 'search', 'reports', 'banking', 'payroll-calc', 'timecard-copy', 'timecard-entry', 'lock-invoice'),
  [int]$Repeats = 3,
  [int]$PauseSeconds = 25,
  [string]$UsersFile = 'users-10.local.json'   # load users (qa-loadtest-4..); lock-invoice, search and banking use users.local.json (admin: Clients / Employees / Banking are /403 for the load users)
)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$list = Join-Path $here "results\baseline-$stamp.txt"   # result folders of this baseline, one per line
New-Item -ItemType Directory -Force (Join-Path $here 'results') | Out-Null
foreach ($flow in $Flows) {
  $n = if ($flow -eq 'lock-invoice') { [Math]::Min($Repeats, 2) } else { $Repeats }
  for ($i = 1; $i -le $n; $i++) {
    Write-Host "=== $flow pass $i of $n  $(Get-Date -Format HH:mm:ss)"
    $before = @(Get-ChildItem (Join-Path $here 'results') -Directory | ForEach-Object Name)
    $uf = if (@('lock-invoice', 'search', 'banking') -contains $flow) { 'users.local.json' } else { $UsersFile }
    & (Join-Path $here 'run.ps1') -Profile check -Flow $flow -Target $Target -UsersFile $uf -Samples -NoThresholds | Out-Null
    $new = Get-ChildItem (Join-Path $here 'results') -Directory | Where-Object { $before -notcontains $_.Name } | Sort-Object Name | Select-Object -Last 1
    if ($new) { Add-Content $list "$flow|$($new.FullName)" } else { Write-Warning "no result folder for $flow pass $i" }
    Start-Sleep -Seconds $PauseSeconds   # also keeps each account under 5 logins a minute
  }
}
Write-Host "=== all passes done; building baseline"
python (Join-Path $here 'baseline.py') $list $Target
