@echo off
set "PROJECT_DIR=%~dp0"
set "BLEND_FILE=%PROJECT_DIR%MCP_PROJECT.blend"
set "BLENDER_EXE=C:\Program Files\Blender Foundation\Blender\blender.exe"

tasklist /FI "IMAGENAME eq ollama.exe" 2>NUL | find /I "ollama.exe" >NUL
if "%ERRORLEVEL%" NEQ "0" (
    start "" ollama serve
    timeout /t 3 /nobreak >NUL
)

tasklist /FI "IMAGENAME eq blender.exe" 2>NUL | find /I "blender.exe" >NUL
if "%ERRORLEVEL%" NEQ "0" (
    start "" "%BLENDER_EXE%" "%BLEND_FILE%"
    timeout /t 5 /nobreak >NUL
)

cd /d "%PROJECT_DIR%"
python agent_2.py
pause