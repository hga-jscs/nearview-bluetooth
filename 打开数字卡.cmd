@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
if not defined GLASSES_HOME set "GLASSES_HOME=%LOCALAPPDATA%\离线眼镜实验"
set "ENGINE=%GLASSES_HOME%\环境\Scripts\pythonw.exe"
if exist "%~dp0.venv\Scripts\pythonw.exe" set "ENGINE=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%ENGINE%" (
  echo 请先双击「安装开发环境.cmd」，详情见 README.md。
  pause
  exit /b 1
)
start "" "%ENGINE%" -B -m 电脑端.数字卡片
endlocal
