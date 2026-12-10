@echo off
rem Pornește BT Foresight accesibil din rețeaua locală (alt PC în același Wi-Fi/LAN).
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Creez mediul virtual si instalez dependentele...
  python -m venv .venv
  .venv\Scripts\python.exe -m pip install -r requirements.txt
)

rem Regula de firewall (o singura data; necesita "Run as administrator"). Daca nu esti admin, se sare peste.
netsh advfirewall firewall show rule name="BT Foresight 8501" >nul 2>&1
if errorlevel 1 (
  netsh advfirewall firewall add rule name="BT Foresight 8501" dir=in action=allow protocol=TCP localport=8501 >nul 2>&1
  if errorlevel 1 (
    echo [!] Nu am putut deschide portul 8501 in firewall. Daca celalalt PC nu se conecteaza,
    echo     da click dreapta pe acest fisier - Run as administrator, o singura data.
  ) else (
    echo Port 8501 deschis in firewall.
  )
)

echo.
echo Pe celalalt PC deschide in browser una dintre adresele de mai jos:
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4"') do echo    http:%%a:8501
echo (foloseste adresa din reteaua Wi-Fi/LAN comuna; ex. 192.168.x.x sau 10.x.x.x)
echo.
echo Oprire: Ctrl+C
.venv\Scripts\python.exe -m streamlit run app.py --server.port 8501 --server.address 0.0.0.0
