@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Dong goi WorkSession.exe ===

rem Uu tien Python co Tk 8.6 (3.13/3.12/3.11): Tk 9 (Python 3.15+) bi loi go tieng Viet voi UniKey
set "PY="
for %%v in (3.13 3.12 3.11 3.14) do (
    if not defined PY (
        py -%%v -c "import tkinter,sys;sys.exit(0 if tkinter.TkVersion<9 else 1)" >nul 2>&1 && set "PY=py -%%v"
    )
)
if not defined PY (
    echo [CANH BAO] Khong tim thay Python co Tk 8.6 - app build ra co the loi go tieng Viet voi UniKey.
    echo Nen cai Python 3.12 hoac 3.13 tu https://www.python.org/downloads/
    set "PY=python"
)
echo Dung: %PY%

if not exist .venv-build %PY% -m venv .venv-build || (echo [LOI] Khong tao duoc venv & pause & exit /b 1)
.venv-build\Scripts\python.exe -m pip install -q pyinstaller
if not exist icon.ico .venv-build\Scripts\python.exe make_icon.py
rem Goi qua "python -m" vi Smart App Control chan pyinstaller.exe
.venv-build\Scripts\python.exe -m PyInstaller --noconfirm --onefile --windowed --name WorkSession --icon icon.ico app.py
echo.
echo Xong: dist\WorkSession.exe
echo Upload len server:  scp dist\WorkSession.exe hosting:~/WorkSession/server/downloads/
pause
