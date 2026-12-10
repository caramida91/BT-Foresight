@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Creez mediul virtual si instalez dependentele...
  python -m venv .venv
  .venv\Scripts\python.exe -m pip install -r requirements.txt
)
echo Pornesc BT Foresight pe http://localhost:8501 ...
start "" /b cmd /c "timeout /t 4 >nul & start http://localhost:8501"
.venv\Scripts\python.exe -m streamlit run app.py --server.port 8501
