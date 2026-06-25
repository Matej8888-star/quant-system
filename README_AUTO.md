# Auction Shadow Mode — Windows Auto-Start

## Enable

```powershell
# Right-click PowerShell → Run as Administrator
cd D:\stock-monitor
.\setup_autostart.ps1
```

Creates: `AuctionShadowMode` scheduled task.
- Trigger: Daily at 09:15
- Project: D:\stock-monitor\
- Script: start_shadow.bat

## Disable

```powershell
# Right-click PowerShell → Run as Administrator
cd D:\stock-monitor
.\remove_autostart.ps1
```

## Verify

```cmd
schtasks /query /tn AuctionShadowMode /v
```

## Manual Start

Double-click `start_shadow.bat` or run:
```cmd
python auction_launcher.py
```
