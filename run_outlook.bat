@echo off
cd /d "%~dp0"
rem === BT Foresight - server pentru add-in-ul Outlook, HTTPS local (https://localhost:3000) ===
rem Outlook cere HTTPS. Certificatul de dezvoltare se instaleaza o singura data cu office-addin-dev-certs (necesita Node.js).

set "CERTDIR=%USERPROFILE%\.office-addin-dev-certs"
if not exist "%CERTDIR%\localhost.crt" (
  where npx >nul 2>nul
  if errorlevel 1 (
    echo Node.js nu este instalat. Instaleaza-l sau foloseste run_outlook_public.bat ^(tunel Cloudflare, fara certificat local^).
    pause
    exit /b 1
  )
  echo Instalez certificatul de dezvoltare ^(accepta dialogul de incredere^)...
  call npx --yes office-addin-dev-certs install
)

if not exist .venv\Scripts\python.exe (
  echo Creez mediul virtual si instalez dependentele...
  python -m venv .venv
  .venv\Scripts\python.exe -m pip install -r requirements.txt
)

set "BT_SSL_CERT=%CERTDIR%\localhost.crt"
set "BT_SSL_KEY=%CERTDIR%\localhost.key"
echo.
echo Manifest add-in:  https://localhost:3000/manifest.xml
echo Instalare: Outlook ^> Get Add-ins ^> My add-ins ^> Custom Add-ins ^> Add from URL
echo.
.venv\Scripts\python.exe -m bt_foresight.outlook
