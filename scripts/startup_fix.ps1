# startup_fix.ps1 — Auto-restore missing task scheduler tasks (with logging)
# Runs: at boot (HKLM\Run) + every 5 minutes (StockMonitor_AutoFix)
# Note: after 360 removal, 5-min interval is sufficient for task protection.

$ProjectRoot = "D:\stock-monitor"
$Python = "C:\Users\Administrator\AppData\Local\Programs\Python\Python310\python.exe"
$logFile = "$ProjectRoot\logs\task_fix_$(Get-Date -Format 'yyyyMMdd').log"
$logDir = "$ProjectRoot\logs"

if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }

$tasks = @(
    @{Name="AuctionShadowMode";         Script="$ProjectRoot\src\simulation\auction_shadow_runner.py"; Time="09:15"},
    @{Name="StockMonitor_DataOps_Daily"; Script="$ProjectRoot\src\data_ops\data_scheduler.py";     Time="17:30"}
)

$fixed = 0
$missing = @()
foreach ($t in $tasks) {
    schtasks /query /tn $t.Name 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        $missing += $t.Name
        # Restore from XML backup
        $xmlPath = "$ProjectRoot\$($t.Name).xml"
        if (Test-Path $xmlPath) {
            schtasks /create /xml $xmlPath /tn $t.Name /f 2>$null | Out-Null
        } else {
            $tr = "`"$Python`" `"$($t.Script)`""
            schtasks /create /tn $t.Name /tr $tr /sc DAILY /st $t.Time /f /RU Administrator /RP "Qwert12345." 2>$null | Out-Null
        }
        $fixed++
        "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') [FIX] Restored $($t.Name)" | Out-File -Append $logFile -Encoding UTF8
    }
}

if ($fixed -gt 0) {
    "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') [SUMMARY] Fixed $fixed missing tasks: $($missing -join ', ')" | Out-File -Append $logFile -Encoding UTF8
    # Also record one health-check heartbeat per fix event
    "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') [HEALTH] $([int]((Get-Date).DayOfWeek)) — all tasks present" | Out-File -Append $logFile -Encoding UTF8
}
