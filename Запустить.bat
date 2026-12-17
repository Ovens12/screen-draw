@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "APP=%~dp0screen_draw.py"

where pyw >nul 2>nul
if not errorlevel 1 (
    start "" pyw -3 "%APP%"
    exit /b
)
where pythonw >nul 2>nul
if not errorlevel 1 (
    start "" pythonw "%APP%"
    exit /b
)
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*") do (
    if exist "%%~fD\pythonw.exe" (
        start "" "%%~fD\pythonw.exe" "%APP%"
        exit /b
    )
)
for /d %%D in ("C:\Python3*") do (
    if exist "%%~fD\pythonw.exe" (
        start "" "%%~fD\pythonw.exe" "%APP%"
        exit /b
    )
)
where py >nul 2>nul
if not errorlevel 1 (
    py -3 "%APP%"
    exit /b
)
python -c "import tkinter" >nul 2>nul
if not errorlevel 1 (
    start "" python "%APP%"
    exit /b
)
echo Python 3 с tkinter не найден.
echo Установи его командой:  winget install -e --id Python.Python.3.12
pause
