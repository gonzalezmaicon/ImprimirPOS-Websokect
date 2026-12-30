@echo off
chcp 65001 >nul
setlocal

set "BASE_DIR=%~dp0"
if exist "%BASE_DIR%impresora.exe" (
    set "EXE_PATH=%BASE_DIR%impresora.exe"
    set "WORK_DIR=%BASE_DIR%"
) else if exist "%BASE_DIR%dist\impresora.exe" (
    set "EXE_PATH=%BASE_DIR%dist\impresora.exe"
    set "WORK_DIR=%BASE_DIR%dist"
) else (
    echo [ERROR] No se encontro impresora.exe en esta carpeta.
    if /i not "%~1"=="--nopause" pause
    exit /b 1
)

set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "LNK_PATH=%STARTUP_DIR%\Impresora.lnk"

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$ws = New-Object -ComObject WScript.Shell; " ^
    "$s = $ws.CreateShortcut($env:LNK_PATH); " ^
    "$s.TargetPath = $env:EXE_PATH; " ^
    "$s.WorkingDirectory = $env:WORK_DIR; " ^
    "$s.IconLocation = $env:EXE_PATH; " ^
    "$s.Description = 'Servicio de Impresora WebSocket'; " ^
    "$s.Save()"

if exist "%LNK_PATH%" (
    echo [OK] Impresora agregada al inicio de Windows correctamente.
    echo      Ejecutable: %EXE_PATH%
    echo      Acceso directo: %LNK_PATH%
) else (
    echo [ERROR] No se pudo crear el acceso directo de inicio.
    if /i not "%~1"=="--nopause" pause
    exit /b 1
)

if /i not "%~1"=="--nopause" pause
endlocal
