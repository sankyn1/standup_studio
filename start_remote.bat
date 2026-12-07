@echo off
REM Starts the app and a PUBLIC ngrok tunnel together.
cd /d "%~dp0"
set STUDIO_PORT=7860
set NGROK_DOMAIN=
if exist .env for /f "usebackq eol=# tokens=1,* delims==" %%a in (".env") do set "%%a=%%b"
echo WARNING: Standup Studio has no login. Anyone who gets the ngrok link can use it,
echo including watching your videos and running renders on this computer.
set ANSWER=
set /p ANSWER=Type YES to open the public link:
if /i not "%ANSWER%"=="YES" exit /b 0
start "Standup Studio" cmd /k run.bat
timeout /t 8 >nul
if "%NGROK_DOMAIN%"=="" (
  ngrok http %STUDIO_PORT%
) else (
  ngrok http --url=%NGROK_DOMAIN% %STUDIO_PORT%
)
