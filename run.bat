@echo off
REM Starts the Job Auto-Apply app at http://127.0.0.1:8000
cd /d "%~dp0"
if not exist .venv (
  echo Creating Python environment...
  python -m venv .venv
  .venv\Scripts\python -m pip install -r backend\requirements.txt
  .venv\Scripts\python -m playwright install chromium
)
if not exist frontend\dist (
  echo Building dashboard...
  pushd frontend && call npm install && call npm run build && popd
)
start "" http://127.0.0.1:8000
cd backend
..\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
