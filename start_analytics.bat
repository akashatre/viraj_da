@echo off
cd /d "%~dp0"
echo Starting Viraj Enterprises Read-Only Analytics Dashboard...
streamlit run app.py --server.port 8502
pause
