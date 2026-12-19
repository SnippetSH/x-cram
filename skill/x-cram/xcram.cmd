@echo off
rem xcram: short entry point for the x-cram tools (Windows PowerShell, cmd).
rem   xcram.cmd COMMAND ...   ==   uv run --project THIS_FOLDER THIS_FOLDER\tools\xcram.py COMMAND ...
rem Python writes files, pipes and child processes in UTF-8 (not cp949 on Korean Windows).
setlocal
set PYTHONUTF8=1
uv run --project "%~dp0." "%~dp0tools\xcram.py" %*
