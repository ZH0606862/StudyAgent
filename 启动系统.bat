@echo off
chcp 65001 >nul
title StudyAgent 智能学习助理 Agent (实验三)
echo ========================================================
echo     StudyAgent 智能学习助理 Agent 正在启动...
echo ========================================================
cd /d "%~dp0"

echo [1/2] 正在后台启动 Web 服务 (端口 5002)...
echo 访问地址: http://127.0.0.1:5002
echo.

:: 延时 2 秒唤起浏览器，确保 Flask 服务已监听端口
start "" powershell -NoProfile -Command "Start-Sleep -Seconds 2; Start-Process 'http://127.0.0.1:5002'"

echo [2/2] 服务运行中（请保持本窗口开启，勿关闭）...
echo 按 Ctrl + C 可停止服务。
echo ========================================================
echo.

".venv\Scripts\python.exe" app.py
pause
