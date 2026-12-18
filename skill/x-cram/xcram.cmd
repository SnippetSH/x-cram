@echo off
rem xcram: short entry point for the x-cram tools (Windows PowerShell, cmd).
rem   xcram.cmd COMMAND ...   ==   uv run --project THIS_FOLDER THIS_FOLDER\tools\xcram.py COMMAND ...
uv run --project "%~dp0." "%~dp0tools\xcram.py" %*
