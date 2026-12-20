@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "QT_QPA_PLATFORM=offscreen"
set "ENGINE=%~dp0.venv\Scripts\python.exe"
if not exist "%ENGINE%" (
  echo 请先运行「安装开发环境.cmd」。
  goto failed
)
"%ENGINE%" -B -m 实验.复现检查 %*
if errorlevel 1 goto failed
"%ENGINE%" -B -m pytest -q -rs -p no:cacheprovider 测试
if errorlevel 1 goto failed
echo 复现检查通过。没有连接手机或调用付费服务。
pause
exit /b 0
:failed
echo 检查未通过，请参照「开发说明\复现指南.md」核对上面的提示。
pause
exit /b 1
