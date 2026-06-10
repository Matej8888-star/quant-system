$projectRoot = "D:\stock-monitor"
$logDir = "$projectRoot\logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

Write-Host "启动 CROWS 平台..." -ForegroundColor Cyan

# 激活虚拟环境
$venvPath = "$projectRoot\.venv\Scripts\Activate.ps1"
if (Test-Path $venvPath) { & $venvPath }

# 启动后端
Write-Host "[1/2] 启动后端API (端口2101)..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit -Command ""cd $projectRoot; python backend/main.py 2>&1 | Tee-Object $logDir\backend.log"""

Start-Sleep -Seconds 3

# 启动前端
Write-Host "[2/2] 启动前端界面 (端口8501)..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit -Command ""cd $projectRoot; streamlit run frontend/app.py --server.port 8501 2>&1 | Tee-Object $logDir\frontend.log"""

Write-Host "前端: http://localhost:8501" -ForegroundColor Green
Write-Host "后端: http://localhost:2101" -ForegroundColor Green
