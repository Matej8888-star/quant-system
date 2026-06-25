# Auction Shadow Mode — Remove Windows Scheduled Task
# Run as Administrator: powershell -ExecutionPolicy Bypass -File remove_autostart.ps1

$TaskName = "AuctionShadowMode"

$isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole] "Administrator")
if (-not $isAdmin) {
    Write-Host "[ERROR] Administrator privileges required. Run as Administrator." -ForegroundColor Red
    exit 1
}

Write-Host "Removing scheduled task: $TaskName ..." -ForegroundColor Yellow
schtasks /delete /tn $TaskName /f

if ($LASTEXITCODE -eq 0) {
    Write-Host "[OK] Task '$TaskName' removed." -ForegroundColor Green
} else {
    Write-Host "[INFO] Task '$TaskName' not found or already removed." -ForegroundColor Cyan
}
