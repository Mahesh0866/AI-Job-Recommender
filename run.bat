@echo off
start "Backend API" cmd /k "call .\.venv\Scripts\activate && uvicorn backend.main:app --reload"
timeout /t 5
start "Frontend UI" cmd /k "call .\.venv\Scripts\activate && streamlit run frontend/app.py"
pause
