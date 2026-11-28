@echo off
setlocal
python -m venv venv
call venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python seed_db.py
echo.
echo NutriBot is ready. Run run.bat next.
pause

