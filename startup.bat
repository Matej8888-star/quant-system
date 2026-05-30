@echo off
echo ============================================
echo  大圣AI交易团队 - 自动启动
echo  %date% %time%
echo ============================================

set PYTHON=d:\stock-monitor\.venv\Scripts\python.exe

echo.
echo [1/3] Starting Streamlit UI (port 8501)...
start "Streamlit" %PYTHON% -m streamlit run d:/stock-monitor/main.py --server.port 8501 --server.headless true

timeout /t 5 /nobreak >nul

echo [2/3] Starting AutoTrader (strategies: zhang_relay + ai_gap_drive)...
start "AutoTrader" %PYTHON% d:/stock-monitor/quant/auto_trader.py

echo [3/3] Starting QMT...
start "" "D:\国金证券QMT交易端\bin.x64\XtItClient.exe"

echo.
echo ============================================
echo  全部启动完成
echo  UI:      http://localhost:8501
echo  QMT:     手动登录
echo ============================================
pause
