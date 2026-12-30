@echo off
chcp 65001 >nul
setlocal

set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "LNK_PATH=%STARTUP_DIR%\Impresora.lnk"

if exist "%LNK_PATH%" (
    del /f /q "%LNK_PATH%"
    echo [OK] Impresora eliminada del inicio de Windows.
) else (
    echo [INFO] Impresora no estaba configurada en el inicio de Windows.
)

if /i not "%~1"=="--nopause" pause
endlocal
