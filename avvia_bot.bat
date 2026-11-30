@echo off
title Bot di trading SIMULATO
cd /d "%~dp0"
start "" "%~dp0dashboard.html" 2>nul
python paper_bot.py
pause
