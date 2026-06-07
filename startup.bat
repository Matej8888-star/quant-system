@echo off
title 量价共振 v2.0 - Production
echo ========================================
echo   量价共振 v2.0 - 生产环境
echo   %date% %time%
echo ========================================

set PYTHON=d:\stock-monitor\.venv\Scripts\python.exe
set PROJECT=d:\stock-monitor

echo.
echo [1/5] Checking QMT connection...
%PYTHON% -c "import sys; sys.path.insert(0,r'D:\国金证券QMT交易端\bin.x64'); from xtquant import xtdata; xtdata.connect(); print('QMT: OK')" 2>nul
if %errorlevel% neq 0 (
    echo QMT: NOT CONNECTED - please start QMT first
    pause
    exit /b 1
)

echo [2/5] Collecting daily limit-up data...
%PYTHON% %PROJECT%/scripts/collect_limit_up.py 2>nul

echo [3/5] Starting Feishu daemon (polling)...
start "FeishuBot" %PYTHON% %PROJECT%/scripts/feishu_daemon.py

echo [4/5] Starting live pipeline (scan + monitor + paper trade)...
start "LivePipeline" %PYTHON% %PROJECT%/scripts/live_pipeline.py

echo [5/5] Starting Streamlit UI...
start "Streamlit" %PYTHON% -m streamlit run d:/stock-monitor/core/app.py --server.port 8501 --server.headless true

timeout /t 8 /nobreak >nul

echo.
echo ========================================
echo   量价共振 v2.0 - All systems go
echo   Dragon PF 2.62 + VCP PF 1.70
echo   Feishu alerts: ON | Paper trade: ON
echo ========================================
pause
