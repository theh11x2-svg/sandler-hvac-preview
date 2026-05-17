@echo off
REM Launch the OSINT Event Alert Agent (Windows).
cd /d "%~dp0"
python agent.py %*
