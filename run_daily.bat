@echo off
setlocal
cd /d C:\Users\Soumyo\Documents\GitHub\photo-submissions

if not exist data\logs mkdir data\logs
for /f %%I in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"') do set TODAY=%%I
set LOGFILE=data\logs\daily-%TODAY%.log

echo [%DATE% %TIME%] Starting photo-ops daily run >> "%LOGFILE%"
.\.venv\Scripts\photo-ops.exe scrape --all >> "%LOGFILE%" 2>&1
.\.venv\Scripts\photo-ops.exe discover >> "%LOGFILE%" 2>&1
.\.venv\Scripts\photo-ops.exe index >> "%LOGFILE%" 2>&1
.\.venv\Scripts\photo-ops.exe match >> "%LOGFILE%" 2>&1
.\.venv\Scripts\photo-ops.exe status >> "%LOGFILE%" 2>&1
echo [%DATE% %TIME%] Finished photo-ops daily run >> "%LOGFILE%"

endlocal
