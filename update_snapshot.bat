@echo off
cd /d "%~dp0"
echo Downloading a fresh READ-ONLY offline snapshot from Viraj Enterprises...
python fetch_snapshot.py
echo.
echo Done! You can now view the updated offline snapshot in Streamlit.
pause
