@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title SkyChat

where py >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3.11 or newer was not found.
    echo Install Python from https://www.python.org/downloads/ and enable "Add Python to PATH".
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creating Python environment...
    py -3 -m venv .venv
    if errorlevel 1 goto :failed
)

echo [2/3] Installing or updating dependencies...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -e .
if errorlevel 1 goto :failed

if not exist ".env" (
    copy /Y ".env.example" ".env" >nul
    powershell -NoProfile -ExecutionPolicy Bypass -Command "$p='.env'; $s=Get-Content $p -Raw; $token=[Convert]::ToBase64String((1..24 | ForEach-Object { [byte](Get-Random -Maximum 256) })); $s=$s -replace 'SKYCHAT_ACCESS_TOKEN=.*', ('SKYCHAT_ACCESS_TOKEN=' + $token); Set-Content -Path $p -Value $s -Encoding utf8"
)

echo [3/3] Starting SkyChat...
start "SkyChat server" /D "%~dp0" cmd /k ""%~dp0.venv\Scripts\python.exe" -m skychat"
timeout /t 3 /nobreak >nul
for /f "delims=" %%U in ('".venv\Scripts\python.exe" -c "from skychat.config import get_settings; from skychat.qr import connection_url; s=get_settings(); print(connection_url(s.port, s.access_token, s.lan_ip))"') do start "" "%%U"
echo.
echo SkyChat is running.
echo Keep the "SkyChat server" window open while using the app.
echo The phone must use the computer's Wi-Fi IP address.
echo.
pause
exit /b 0

:failed
echo.
echo [ERROR] SkyChat could not be started.
pause
exit /b 1
