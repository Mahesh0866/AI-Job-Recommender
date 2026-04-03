@echo off
echo =======================================================
echo     Starting AI Job Recommender ^& Analytics Platform
echo =======================================================
echo.

set PYTHON=D:\vs\Ai-job Recommendation\.venv\Scripts\python.exe

echo Starting Backend...
start "Backend" cmd /k ""%PYTHON%" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload"

echo Waiting for backend (3s)...
timeout /t 3 >nul

echo Starting Frontend...
start "Frontend" cmd /k ""%PYTHON%" -m streamlit run frontend/Search_Jobs.py"

echo.
echo Services active!
pause
