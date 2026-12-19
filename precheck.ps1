# Pre-check before a load run: is everything ready? READ-ONLY - it opens no browser and changes nothing in the app
# (one HTTP GET to the app's start page, reads the files in data\ and config\, lists the processes on this PC).
#   .\precheck.ps1                                   # mixed run, 5 users, LOCAL_03
#   .\precheck.ps1 -Vus 10 -Flow mixed
#   .\precheck.ps1 -Flow payroll-calc -Vus 2
# Result lines: OK / WARN (read it, run may still be fine) / FAIL (fix first). Exit code 1 if any FAIL.
param(
  [string]$Target = 'local03',
  [string]$Flow = 'mixed',
  [int]$Vus = 5,
  [string]$UsersFile = 'users.local.json'
)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$script:fail = 0; $script:warn = 0
function Say($level, $text) {
  if ($level -eq 'FAIL') { $script:fail++ } elseif ($level -eq 'WARN') { $script:warn++ }
  $color = @{ OK = 'Green'; WARN = 'Yellow'; FAIL = 'Red' }[$level]
  Write-Host ("{0,-5} {1}" -f $level, $text) -ForegroundColor $color
}
function ReadJson($name) {
  $p = Join-Path $here "data\$name"
  if (-not (Test-Path $p)) { return $null }
  try { return Get-Content $p -Raw -Encoding UTF8 | ConvertFrom-Json } catch { Say 'FAIL' "data\$name is not valid JSON: $($_.Exception.Message)"; return $null }
}
Write-Host "Pre-check  target=$Target  flow=$Flow  users=$Vus  $(Get-Date -Format 'yyyy-MM-dd HH:mm')"

# --- 1. tools ---
$k6 = (Get-Command k6 -ErrorAction SilentlyContinue).Source
if (-not $k6) { $k6 = Join-Path $env:ProgramFiles 'k6\k6.exe' }
if (Test-Path $k6) { Say 'OK' "k6 found: $((& $k6 version) -join ' ')" } else { Say 'FAIL' 'k6 not found (winget install k6 --source winget)' }
$chrome = $env:K6_BROWSER_EXECUTABLE_PATH
if (-not $chrome -or -not (Test-Path $chrome)) {
  $chrome = @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if ($chrome) { Say 'OK' "Chrome found: $chrome" } else { Say 'FAIL' 'Chrome not found (set K6_BROWSER_EXECUTABLE_PATH)' }

# --- 2. environment approved + app answering ---
$envText = Get-Content (Join-Path $here 'config\environments.js') -Raw
$m = [regex]::Match($envText, "$Target\s*:\s*\{[^}]*baseUrl:\s*'([^']*)'[^}]*allowed:\s*(true|false)")
if (-not $m.Success) { Say 'FAIL' "target '$Target' not found in config\environments.js" }
else {
  $url = $m.Groups[1].Value
  if ($m.Groups[2].Value -ne 'true' -or -not $url) { Say 'FAIL' "target '$Target' is not approved for load tests (allowed: false or no URL)" }
  else {
    try {
      $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 15
      Say 'OK' "$Target app answers: $url -> HTTP $($r.StatusCode) in this check"
    } catch { Say 'FAIL' "$Target app does not answer at $url : $($_.Exception.Message)" }
  }
}

# --- 3. logins ---
$u = ReadJson $UsersFile
if (-not $u) { Say 'FAIL' "data\$UsersFile missing" }
else {
  $users = @($u.users)
  $empty = @($users | Where-Object { -not $_.email -or -not $_.password })
  if ($empty.Count) { Say 'FAIL' "$($empty.Count) login(s) in $UsersFile have an empty email or password" }
  $dups = @($users | Group-Object { $_.email.ToLower() } | Where-Object Count -gt 1)
  if ($dups.Count) { Say 'WARN' "same email twice in $UsersFile : $($dups.Name -join ', ')" }
  if ($users.Count -ge $Vus) { Say 'OK' "$($users.Count) logins for $Vus users (one login each)" }
  else { Say 'WARN' "only $($users.Count) logins for $Vus users: some users share an account (more than 5 sign-ins a minute on one account are blocked; two users on one account may disturb each other)" }
}

# --- 4. what the mix needs (k6 inspect lists the planned users, nothing is run) ---
$need = @{}
if (Test-Path $k6) {
  $prof = 'load'
  $raw = & $k6 inspect -e "PROFILE=$prof" -e "TARGET=$Target" -e "FLOW=$Flow" -e "VUS=$Vus" (Join-Path $here 'main.js') 2>&1
  try {
    $j = ($raw -join "`n") | ConvertFrom-Json
    Say 'OK' 'main.js, config\mix.js and config\profiles.js load without error'
    if ($Flow -eq 'mixed') {
      foreach ($s in $j.scenarios.PSObject.Properties) { $f = $s.Value.env.USER_FLOW; if ($f) { $need[$f] = 1 + [int]$need[$f] } }
    } else { $need[$Flow] = $Vus }
    Say 'OK' ('plan: ' + (($need.GetEnumerator() | Sort-Object Name | ForEach-Object { "$($_.Name) x$($_.Value)" }) -join ', '))
  } catch { Say 'FAIL' "k6 could not read the test scripts: $(($raw | Select-Object -First 3) -join ' | ')" }
}
function Count-Of($flowNames) { $n = 0; foreach ($f in $flowNames) { $n += [int]$need[$f] }; return $n }

# --- 5. data each flow needs ---
$tc = ReadJson 'timecards.local.json'
$wk = Count-Of @('timecard-copy', 'timecard-entry')
if ($wk -gt 0) {
  if (-not $tc) { Say 'FAIL' 'data\timecards.local.json missing (workers for the timecard flows)' }
  else {
    $n = @($tc.items).Count
    if ($tc.target -and $tc.target -ne $Target) { Say 'FAIL' "timecards.local.json was made for '$($tc.target)', not '$Target'" }
    elseif ($n -ge $wk) { Say 'OK' "timecard workers: $n listed for $wk timecard users" }
    else { Say 'WARN' "timecard workers: $n listed for $wk timecard users (some share a worker and clash)" }
  }
}
$pc = ReadJson 'runs.local.json'
$pr = Count-Of @('payroll-calc')
if ($pr -gt 0) {
  if (-not $pc) { Say 'FAIL' 'data\runs.local.json missing (payroll runs for payroll-calc)' }
  else {
    $n = @($pc.runs).Count
    if ($pc.target -and $pc.target -ne $Target) { Say 'FAIL' "runs.local.json was made for '$($pc.target)', not '$Target'" }
    elseif ($n -ge $pr) { Say 'OK' "payroll runs: $n listed for $pr payroll users" }
    else { Say 'WARN' "payroll runs: $n listed for $pr payroll users (some share a run)" }
  }
}
$li = Count-Of @('lock-invoice')
if ($li -gt 0) {
  $lk = ReadJson 'lockruns.local.json'
  if (-not $lk) { Say 'FAIL' 'data\lockruns.local.json missing (periods for lock-invoice)' }
  elseif (@($lk.items).Count -lt $li) { Say 'WARN' "lock-invoice: $(@($lk.items).Count) period(s) listed for $li user(s); each pass leaves a Voided run + draft invoice" }
  else { Say 'OK' "lock-invoice periods: $(@($lk.items).Count) listed for $li user(s) (each pass leaves a Voided run + draft invoice)" }
}

# --- 6. thresholds ---
$bl = ReadJson 'baseline.local.json'
if ($bl) { Say 'OK' "baseline file present (passes: $((($bl.passes.PSObject.Properties | ForEach-Object { "$($_.Name) $($_.Value)" }) -join ', '))) - thresholds.js must come from the FINAL baseline" } else { Say 'WARN' 'no data\baseline.local.json: limits are placeholders' }
$tn = Join-Path $here 'config\thresholds.next.js'; $tt = Join-Path $here 'config\thresholds.js'
if ((Test-Path $tn) -and (Test-Path $tt) -and ((Get-Item $tn).LastWriteTime -gt (Get-Item $tt).LastWriteTime)) {
  Say 'WARN' 'config\thresholds.next.js is newer than thresholds.js: the new limits are not swapped in yet (swap only after the final baseline)'
}

# --- 7. this PC: quiet enough? ---
$os = Get-CimInstance Win32_OperatingSystem
$freeGb = [math]::Round($os.FreePhysicalMemory / 1MB, 1)
$perUser = 0.8
$needGb = [math]::Round(1.5 + $Vus * $perUser, 1)
if ($freeGb -ge $needGb) { Say 'OK' "free memory $freeGb GB (about $needGb GB wanted for $Vus Chrome users)" }
elseif ($freeGb -ge 2) { Say 'WARN' "free memory $freeGb GB, about $needGb GB wanted for $Vus Chrome users: close apps or start users further apart (`$env:STAGGER='40')" }
else { Say 'FAIL' "free memory only $freeGb GB" }
$cpu = [math]::Round((Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average, 0)
if ($cpu -le 40) { Say 'OK' "CPU load now $cpu %" } else { Say 'WARN' "CPU load now $cpu %: something else is working on this PC" }
$busy = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -match '^(python|pythonw|pytest|node|chrome|msedge|firefox|k6)$' })
if ($busy.Count) {
  $sum = ($busy | Group-Object ProcessName | ForEach-Object { "$($_.Name) x$($_.Count)" }) -join ', '
  Say 'WARN' "other test/browser processes running: $sum (a load run needs the PC quiet; Chrome windows of your own count too)"
} else { Say 'OK' 'no python / node / browser / k6 processes running' }
$old = @(Get-ChildItem $env:TEMP -Directory -Filter 'k6browser-data-*' -ErrorAction SilentlyContinue)
if ($old.Count) { Say 'WARN' "$($old.Count) leftover k6 Chrome profile folder(s) in TEMP (run.ps1 removes them after a run)" }
$drive = Get-PSDrive -Name ($here.Substring(0, 1)) -ErrorAction SilentlyContinue
if ($drive) { $gb = [math]::Round($drive.Free / 1GB, 1); if ($gb -ge 5) { Say 'OK' "free disk $gb GB for results" } else { Say 'WARN' "free disk only $gb GB (soak samples and screenshots are big)" } }

Write-Host ''
Write-Host "Result: $script:fail FAIL, $script:warn WARN" -ForegroundColor $(if ($script:fail) { 'Red' } elseif ($script:warn) { 'Yellow' } else { 'Green' })
exit ([int]($script:fail -gt 0))
