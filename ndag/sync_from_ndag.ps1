# Copies the ndag replication results to this PC (results_ndag\), without model
# checkpoints. Safe to run at any time; files are overwritten with newer copies.
# Scheduled by the "SPARC-FL ndag results sync" task every 6 hours.
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$dest = Join-Path $repo 'results_ndag'
$logFile = Join-Path $dest 'sync.log'
$remote = '~/Desktop/AAR/SPARCFL'
New-Item -ItemType Directory -Force $dest | Out-Null
$stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
# results/*_segment_timing_20261103 are symlinks to ndag's own ndag_*_segment_timing
# folders (needed by review3_analysis.py); the real folders are copied, so skip the links.
$remoteCmd = "cd $remote && tar -czf - --exclude='*.pt' --exclude='.runtime' --exclude='*.tmp' --exclude='results/*_segment_timing_20261103' --ignore-failed-read TRACKER.md results ndag/state ndag/logs 2>/dev/null"
# cmd.exe keeps the binary stream intact between ssh and tar.
cmd /c "ssh -o BatchMode=yes -o ConnectTimeout=20 antiflipper-gpu `"$remoteCmd`" | tar -xzf - -C `"$dest`""
$code = $LASTEXITCODE
$runs = (Get-ChildItem (Join-Path $dest 'results') -Recurse -Filter 'summary.json' -ErrorAction SilentlyContinue).Count
Add-Content $logFile "$stamp exit=$code summary.json files=$runs"
if ($code -ne 0) { exit $code }
