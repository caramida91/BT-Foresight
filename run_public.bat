@echo off
cd /d "%~dp0"
rem === BT Foresight - acces public temporar (Cloudflare Quick Tunnel) ===
rem Linkul https://....trycloudflare.com apare in fereastra "Tunel" si este valabil cat timp ambele ferestre raman deschise.

where cloudflared >nul 2>nul
if errorlevel 1 (
  if exist "%ProgramFiles(x86)%\cloudflared\cloudflared.exe" set "PATH=%PATH%;%ProgramFiles(x86)%\cloudflared"
  if exist "%ProgramFiles%\cloudflared\cloudflared.exe" set "PATH=%PATH%;%ProgramFiles%\cloudflared"
)
where cloudflared >nul 2>nul
if errorlevel 1 (
  echo cloudflared nu este instalat. Ruleaza: winget install --id Cloudflare.cloudflared
  pause
  exit /b 1
)

if not exist .venv\Scripts\python.exe (
  echo Creez mediul virtual si instalez dependentele...
  python -m venv .venv
  .venv\Scripts\python.exe -m pip install -r requirements.txt
)

echo Pornesc aplicatia (fereastra "BT Foresight")...
start "BT Foresight" cmd /k ".venv\Scripts\python.exe -m streamlit run app.py --server.port 8501 --server.headless true"
timeout /t 6 >nul

echo Pornesc tunelul (fereastra "Tunel") - cauta linkul https://....trycloudflare.com
start "Tunel" cmd /k "cloudflared tunnel --url http://localhost:8501"

echo.
echo ATENTIE: linkul este public si fara autentificare; aplicatia foloseste cheia API din .env.
echo Pentru oprire inchide ambele ferestre (BT Foresight si Tunel). Nu lasa laptopul sa intre in sleep.
pause
