# restore_tasks.ps1 — Restore Task Scheduler from XML backup
# Run as Administrator after Windows reboot if tasks are missing.

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir

$tasks = @(
    @{Name="AuctionShadowMode";     Xml="$ProjectRoot\AuctionShadowMode.xml"},
    @{Name="StockMonitor_DataOps_Daily"; Xml="$ProjectRoot\StockMonitor_DataOps_Daily.xml"}
)

Write-Host "========================================" -ForegroundColor Cyan
Write-Host " Restore Task Scheduler from XML backup" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

foreach ($task in $tasks) {
    $name = $task.Name
    $xml  = $task.Xml

    if (-not (Test-Path $xml)) {
        Write-Host "[FAIL] XML not found: $xml" -ForegroundColor Red
        continue
    }

    # Delete existing task if present
    schtasks /delete /tn $name /f 2>$null | Out-Null

    # Restore from XML
    $result = schtasks /create /xml $xml /tn $name /f 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Host "[OK] $name restored" -ForegroundColor Green
    } else {
        Write-Host "[FAIL] $name : $result" -ForegroundColor Red
    }
}

Write-Host ""
Write-Host "Done. Verify with: schtasks /query /tn AuctionShadowMode" -ForegroundColor White
