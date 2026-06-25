# Auction Shadow Mode — Windows Scheduled Task Setup
# Run as Administrator: powershell -ExecutionPolicy Bypass -File setup_autostart.ps1

$TaskName = "AuctionShadowMode"
$ProjectRoot = "D:\stock-monitor"
$BatchFile = "$ProjectRoot\start_shadow.bat"
$StartTime = "09:15"

# ── Admin check ──
$isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole] "Administrator")
if (-not $isAdmin) {
    Write-Host "[ERROR] Administrator privileges required." -ForegroundColor Red
    Write-Host "  Right-click PowerShell → Run as Administrator"
    Write-Host "  Then: cd D:\stock-monitor ; .\setup_autostart.ps1"
    exit 1
}

Write-Host "=======================================" -ForegroundColor Cyan
Write-Host " Auction Shadow Mode Autostart Setup" -ForegroundColor Cyan
Write-Host "=======================================" -ForegroundColor Cyan
Write-Host ""

# ── Verify files exist ──
if (-not (Test-Path $BatchFile)) {
    Write-Host "[ERROR] $BatchFile not found" -ForegroundColor Red
    exit 1
}

# ── Remove old task if exists ──
$existing = schtasks /query /tn $TaskName 2>$null
if ($LASTEXITCODE -eq 0) {
    Write-Host "[INFO] Removing existing task..." -ForegroundColor Yellow
    schtasks /delete /tn $TaskName /f
}

# ── Create new task ──
Write-Host "[INFO] Creating scheduled task..." -ForegroundColor Green
schtasks /create `
    /tn $TaskName `
    /tr "cmd /c `"$BatchFile`"" `
    /sc DAILY `
    /st $StartTime `
    /sd (Get-Date -Format "yyyy/MM/dd") `
    /ru SYSTEM `
    /rl HIGHEST `
    /f

if ($LASTEXITCODE -eq 0) {
    Write-Host "" -ForegroundColor Green
    Write-Host "[OK] Task '$TaskName' created." -ForegroundColor Green
    Write-Host "  Task:   $TaskName"
    Write-Host "  Trigger: Daily at $StartTime"
    Write-Host "  Script: $BatchFile"
    Write-Host ""
    Write-Host "To verify:  schtasks /query /tn $TaskName /v"
    Write-Host "To remove:  .\remove_autostart.ps1"
} else {
    Write-Host "[ERROR] Failed to create task. Try running schtasks manually." -ForegroundColor Red
}
