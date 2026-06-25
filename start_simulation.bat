@echo off
chcp 65001 >nul
cd /d d:\stock-monitor
"D:\国金证券QMT交易端\bin.x64\python.exe" run_simulation_production.py >> logs\simulation\auto_run_%date:~0,4%%date:~5,2%%date:~8,2%.log 2>&1ls d:/stock-monitor/start_simulation.bat