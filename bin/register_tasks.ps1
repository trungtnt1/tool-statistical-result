# Register Windows scheduled tasks for the current user (no admin rights needed):
#   "Vietlott Daily Crawl"  runs bin\crawl_daily.ps1 at 13:00 and 23:00 every day
#                           (missed runs start as soon as the machine is on again)
#   "Vietlott Report Server" (only with -Server) starts the API + web at logon on port 8000
# Remove them with:  .\bin\register_tasks.ps1 -Remove

param(
    [switch]$Server,
    [switch]$Remove,
    [string[]]$Times = @("13:00", "23:00")
)

$root = Split-Path -Parent $PSScriptRoot
$crawlTask = "Vietlott Daily Crawl"
$serverTask = "Vietlott Report Server"

if ($Remove) {
    foreach ($t in $crawlTask, $serverTask) {
        if (Get-ScheduledTask -TaskName $t -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $t -Confirm:$false
            Write-Output "Removed: $t"
        }
    }
    return
}

$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1) -MultipleInstances IgnoreNew

# conhost --headless gives the scripts a console without any window. A plain "powershell -WindowStyle Hidden"
# opens in Windows Terminal on Windows 11, and closing that window kills the run (exit 0xC000013A).
$crawlAction = New-ScheduledTaskAction -Execute "conhost.exe" -WorkingDirectory $root `
    -Argument "--headless powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$root\bin\crawl_daily.ps1`""
$triggers = $Times | ForEach-Object { New-ScheduledTaskTrigger -Daily -At $_ }
Register-ScheduledTask -TaskName $crawlTask -Action $crawlAction -Trigger $triggers -Settings $settings `
    -Description "Crawl Vietlott results into $root\data" -Force | Out-Null
Write-Output "Registered: $crawlTask at $($Times -join ', ') daily"

if ($Server) {
    $serverAction = New-ScheduledTaskAction -Execute "conhost.exe" -WorkingDirectory $root `
        -Argument "--headless `"$root\.venv\Scripts\vietlott-api.exe`" --host 0.0.0.0 --port 8000"
    $serverSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries `
        -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
    Register-ScheduledTask -TaskName $serverTask -Action $serverAction -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME) `
        -Settings $serverSettings -Description "Vietlott API + report web on port 8000" -Force | Out-Null
    Write-Output "Registered: $serverTask at logon (http://localhost:8000)"
}
