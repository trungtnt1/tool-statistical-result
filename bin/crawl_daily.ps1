# Crawl every Vietlott product with the Python crawler, backfill recent gaps of Keno/Bingo18,
# write logs\crawl_<date>.log and data\crawl_status.json (read by the report web app),
# then commit data\ and push it to the "mine" remote (GitHub -> Vercel redeploy).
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

# the status file lives in data/ so it is committed and the deployed web (Vercel) can show it too
$statusFile = Join-Path $root "data\crawl_status.json"
$status = [ordered]@{
    started_at  = $startedAt.ToString("o")
    finished_at = (Get-Date).ToString("o")
    failed      = $failed
    products    = $results
}
$status | ConvertTo-Json -Depth 4 | Set-Content -Path $statusFile -Encoding utf8

# commit the new data and push it to GitHub ($Remote/main); Vercel redeploys from there
function Invoke-Git([string]$arguments) {
    cmd /c "git $arguments >> `"$log`" 2>&1"
    return ($LASTEXITCODE -eq 0)
}
$Remote = "mine"
$branch = (git rev-parse --abbrev-ref HEAD).Trim()
if ($branch -ne "main") {
    Write-Log "skip push: checked out branch is '$branch', not main"
} else {
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    # commit only data/, leaving any other local edits alone
    Invoke-Git "add data" | Out-Null
    git diff --cached --quiet -- data
    if ($LASTEXITCODE -eq 0) {
        Write-Log "no data change to commit"
    } elseif (Invoke-Git "commit -m `"update data @ $stamp`" -- data") {
        $pushed = Invoke-Git "push $Remote HEAD:main"
        if (-not $pushed) {
            Write-Log "push rejected, rebasing on $Remote/main and retrying"
            $pushed = (Invoke-Git "pull --rebase --autostash $Remote main") -and (Invoke-Git "push $Remote HEAD:main")
        }
        Write-Log $(if ($pushed) { "pushed data to $Remote/main" } else { "PUSH FAILED" })
        if (-not $pushed) { $failed += "git-push" }
    } else {
        Write-Log "COMMIT FAILED"
        $failed += "git-commit"
    }
}

# keep 30 days of logs
Get-ChildItem $logDir -Filter "crawl_*.log" | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-30) } | Remove-Item -Force

if ($failed.Count -gt 0) { exit 1 }
