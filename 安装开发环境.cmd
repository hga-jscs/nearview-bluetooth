@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0安装开发环境.ps1" %*
if errorlevel 1 (
 echo 安装未完成，请查看提示。
 pause
 exit /b 1
)
echo 安装完成，可以双击「查看视觉测试」或「开始联测」。
pause
endlocal
