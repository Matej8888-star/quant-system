# setup_data_ops_autostart.ps1
# Register DataOps daily pipeline in Windows Task Scheduler.
# Runs daily at 16:00 (post-market).
# Run this script as Administrator.

param(
    [string]$PythonPath = "C:\Users\Administrator\AppData\Local\Programs\Python\Python310\python.exe",
    [string]$ScriptPath = "D:\stock-monitor\src\data_ops\data_scheduler.py",
    [string]$TaskName = "StockMonitor_DataOps_Daily",
    [string]$StartTime = "16:00"
)

$ErrorActionPreference = "Stop"

Write-Host "=== DataOps Windows Task Scheduler Setup ==="
Write-Host "Task Name: $TaskName"
Write-Host "Python:    $PythonPath"
Write-Host "Script:    $ScriptPath"
Write-Host "Time:      $StartTime daily"
Write-Host ""

# Verify Python exists
if (-not (Test-Path $PythonPath)) {
    Write-Error "Python not found at: $PythonPath"
    Write-Host "Hint: Adjust -PythonPath parameter"
    exit 1
}

# Verify script exists
if (-not (Test-Path $ScriptPath)) {
    Write-Error "Script not found at: $ScriptPath"
    exit 1
}

# Make log/report directories
$dirs = @(
    "D:\stock-monitor\logs",
    "D:\stock-monitor\reports",
    "D:\stock-monitor\data\raw_akshare\stock_info",
    "D:\stock-monitor\data\raw_akshare\financial",
    "D:\stock-monitor\data\raw_akshare\sector",
    "D:\stock-monitor\data\raw_akshare\news",
    "E:\quant_data\qmt_backup\1m",
    "E:\quant_data\qmt_backup\5m",
    "E:\quant_data\qmt_backup\tick",
    "E:\quant_data\qmt_backup\financial",
    "E:\quant_data\archive"
)
foreach ($d in $dirs) {
    if (-not (Test-Path $d)) {
        New-Item -ItemType Directory -Path $d -Force | Out-Null
        Write-Host "[OK] Created: $d"
    } else {
        Write-Host "[OK] Exists: $d"
    }
}

# Remove existing task if present
$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host ""
    Write-Host "Removing existing task: $TaskName"
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
}

# Create scheduled task action
$action = New-ScheduledTaskAction -Execute $PythonPath `
    -Argument "`"$ScriptPath`"" `
    -WorkingDirectory "D:\stock-monitor"

# Daily trigger at specified time
$trigger = New-ScheduledTaskTrigger -Daily -At $StartTime

# Task settings
$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 4) `
    -RestartCount 1 `
    -RestartInterval (New-TimeSpan -Minutes 5)

# Run as current user (no password needed for local task)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME `
    -LogonType Interactive `
    -RunLevel Limited

# Register
Register-ScheduledTask -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Description "Stock Monitor — Daily DataOps pipeline (post-market 16:00)" `
    -Force

Write-Host ""
Write-Host "=== Task Registered Successfully ==="
Write-Host "Task:  $TaskName"
Write-Host "Time:  $StartTime daily"
Write-Host ""
Write-Host "To test manually:"
Write-Host "  Start-ScheduledTask -TaskName '$TaskName'"
Write-Host ""
Write-Host "To view task:"
Write-Host "  Get-ScheduledTask -TaskName '$TaskName'"
Write-Host ""
Write-Host "To remove task:"
Write-Host "  Unregister-ScheduledTask -TaskName '$TaskName'"
