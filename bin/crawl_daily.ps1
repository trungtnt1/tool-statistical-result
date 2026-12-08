# Crawl every Vietlott product with the Python crawler, backfill recent gaps of Keno/Bingo18,
# and write logs\crawl_<date>.log plus logs\crawl_status.json (read by the report web app).
# Run by the Windows scheduled task "Vietlott Daily Crawl" (see bin\register_tasks.ps1).

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$logDir = Join-Path $root "logs"
New-Item -ItemType Directory -Force $logDir | Out-Null
$log = Join-Path $logDir ("crawl_{0}.log" -f (Get-Date -Format "yyyy-MM-dd"))
$crawl = Join-Path $root ".venv\Scripts\vietlott-crawl.exe"
$missing = Join-Path $root ".venv\Scripts\vietlott-missing.exe"
$env:LOGURU_LEVEL = "INFO"
$env:PYTHONIOENCODING = "utf-8"

function Write-Log($msg) {
    $line = "{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
    Add-Content -Path $log -Value $line -Encoding utf8
}

# run through cmd so stdout/stderr land in the log as plain UTF-8 (PowerShell 5.1 redirection writes UTF-16)
function Invoke-Logged($exe, $arguments) {
    cmd /c "`"$exe`" $arguments >> `"$log`" 2>&1"
}

$products = "power_655", "power_645", "power_535", "keno", "3d", "3d_pro", "bingo18"
$startedAt = Get-Date
$results = [ordered]@{}
$failed = @()

Write-Log "=== start crawl ==="
foreach ($p in $products) {
    $t = Get-Date
    Write-Log "crawl $p"
    Invoke-Logged $crawl $p
    $ok = ($LASTEXITCODE -eq 0)
    if ($ok -and ($p -in "keno", "bingo18")) {
        Write-Log "backfill missing $p"
        Invoke-Logged $missing "$p --limit 10"
        $ok = ($LASTEXITCODE -eq 0)
    }
    if (-not $ok) { $failed += $p }
    $results[$p] = [ordered]@{ ok = $ok; seconds = [math]::Round(((Get-Date) - $t).TotalSeconds, 1) }
    Write-Log ("{0} -> {1}" -f $p, $(if ($ok) { "OK" } else { "FAILED (exit $LASTEXITCODE)" }))
}
Write-Log "=== done, failed: $($failed -join ', ') ==="

[ordered]@{
    started_at  = $startedAt.ToString("o")
    finished_at = (Get-Date).ToString("o")
    log_file    = $log
    failed      = $failed
    products    = $results
} | ConvertTo-Json -Depth 4 | Set-Content -Path (Join-Path $logDir "crawl_status.json") -Encoding utf8

# keep 30 days of logs
Get-ChildItem $logDir -Filter "crawl_*.log" | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-30) } | Remove-Item -Force

if ($failed.Count -gt 0) { exit 1 }
