@echo off
cd /d "%~dp0"
rem === BT Foresight - add-in Outlook prin tunel public Cloudflare (HTTPS valid, fara certificat local) ===
rem Linkul https://....trycloudflare.com apare in fereastra "Tunel". Manifestul este la <link>/manifest.xml
rem si contine automat acel link. Linkul se schimba la fiecare pornire => reinstaleaza add-in-ul.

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

rem Recomandat pentru acces public: un token simplu, cerut de /api/check (se introduce in panoul add-in-ului).
if "%BT_OUTLOOK_TOKEN%"=="" echo ATENTIE: BT_OUTLOOK_TOKEN nu este setat - oricine are linkul poate apela /api/check.

echo Pornesc serverul add-in (fereastra "BT Outlook API")...
start "BT Outlook API" cmd /k ".venv\Scripts\python.exe -m bt_foresight.outlook"
timeout /t 5 >nul

echo Pornesc tunelul (fereastra "Tunel") - cauta linkul https://....trycloudflare.com
start "Tunel" cmd /k "cloudflared tunnel --url http://localhost:3000"

echo.
echo Dupa ce apare linkul: deschide <link>/manifest.xml si instaleaza add-in-ul (Add from URL / Add from file).
echo Pentru oprire inchide ambele ferestre.
pause
