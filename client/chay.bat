@echo off
chcp 65001 >nul
cd /d "%~dp0"

rem App chi dung thu vien chuan cua Python, khong can pip install.
rem Uu tien Python co Tk 8.6 (3.13/3.12/3.11): Tk 9 (Python 3.15+) bi loi go tieng Viet voi UniKey.
set "PYW="
for %%v in (3.13 3.12 3.11 3.14) do (
    if not defined PYW (
        for /f "usebackq delims=" %%p in (`py -%%v -c "import tkinter,sys,os;sys.exit(1) if tkinter.TkVersion>=9 else print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))" 2^>nul`) do set "PYW=%%p"
    )
)
if not defined PYW (
    for /f "delims=" %%i in ('where pythonw 2^>nul') do if not defined PYW set "PYW=%%i"
    if defined PYW (
        echo [LUU Y] Python tren may dung Tk 9 - neu go tieng Viet bi nhay chu, hay cai them Python 3.12
        echo         tu https://www.python.org/downloads/release/python-3129/ roi chay lai file nay.
        ping -n 7 127.0.0.1 >nul
    )
)
if not defined PYW (
    echo [LOI] May chua cai Python.
    echo Tai Python 3.12 tai https://www.python.org/downloads/release/python-3129/
    echo Khi cai nho tick "Add python.exe to PATH". Cai xong, chay lai file nay.
    pause
    exit /b 1
)

"%PYW%" -c "import tkinter, urllib.request" >nul 2>&1
if errorlevel 1 (
    echo [LOI] Python tren may khong chay duoc hoac thieu tkinter.
    echo Cai lai Python tu https://www.python.org/downloads/ - chon day du tuy chon mac dinh.
    pause
    exit /b 1
)

rem Tao (hoac cap nhat) shortcut ngoai Desktop, dung logo WorkSession
powershell -NoProfile -Command "$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell).CreateShortcut($d+'\WorkSession.lnk'); $s.TargetPath='%PYW%'; $s.Arguments='\"%~dp0app.py\"'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%~dp0icon.ico'; $s.Save()"

start "" "%PYW%" "%~dp0app.py"
