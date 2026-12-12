@echo off
rem Install into Resolve's Scripts menu (Workspace > Scripts > Utility) on Windows. Safe to re-run to update.
setlocal
set "HERE=%~dp0"
set "LIB=%APPDATA%\ResolveFrameCheck"
set "DEST=%APPDATA%\Blackmagic Design\DaVinci Resolve\Support\Fusion\Scripts\Utility"
if not exist "%HERE%framecheck\core.py" goto unzip

if not exist "%LIB%" mkdir "%LIB%"
if not exist "%DEST%" mkdir "%DEST%"
if exist "%LIB%\framecheck" rmdir /s /q "%LIB%\framecheck"
xcopy "%HERE%framecheck" "%LIB%\framecheck" /e /i /y /q >nul
if errorlevel 1 goto failed
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $n='Raw vs Transcode Frame Check.py'; $t=[IO.File]::ReadAllText($env:HERE+$n); [IO.File]::WriteAllText((Join-Path $env:DEST $n), $t.Replace('__INSTALL_DIR__', $env:LIB))"
if errorlevel 1 goto failed

echo Installed. Restart Resolve, then Workspace ^> Scripts ^> Utility ^> Raw vs Transcode Frame Check
pause
exit /b 0

:unzip
echo Unzip the whole download first (right-click the zip, Extract All), then run install.bat again.
pause
exit /b 1

:failed
echo Install FAILED. See the message above.
pause
exit /b 1
