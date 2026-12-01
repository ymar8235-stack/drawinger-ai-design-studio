@echo off
if "%BOT_TOKEN%"=="" (
  echo BOT_TOKEN is not set. Run:  set BOT_TOKEN=your_token_here
  exit /b 1
)
python run.py
