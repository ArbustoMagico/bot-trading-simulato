@echo off
title Dashboard bot simulato
cd /d "%~dp0"
echo Scarico gli ultimi risultati da GitHub...
git checkout -q -- stato.json dashboard.html 2>nul
git pull -q --rebase
start "" "%~dp0dashboard.html"
