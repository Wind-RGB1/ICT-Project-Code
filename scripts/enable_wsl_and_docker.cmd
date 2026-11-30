@echo off
chcp 65001 >nul
setlocal

rem ============================================================================
rem  一键修好 Docker Desktop：启用 WSL2 所需 Windows 功能
rem  用法：右键本文件 → 以管理员身份运行
rem  完成后必须重启电脑，再打开 Docker Desktop
rem ============================================================================

net session >nul 2>&1
if errorlevel 1 (
    echo.
    echo  [!] 当前不是管理员，正在申请提权，请在弹窗里点"是"...
    powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0'"
    exit /b
)

echo ============================================================
echo   Step 1/3  启用 适用于 Linux 的 Windows 子系统
echo ============================================================
dism.exe /online /enable-feature /featurename:Microsoft-Windows-Subsystem-Linux /all /norestart
if errorlevel 1 goto :fail

echo.
echo ============================================================
echo   Step 2/3  启用 虚拟机平台（WSL2 依赖）
echo ============================================================
dism.exe /online /enable-feature /featurename:VirtualMachinePlatform /all /norestart
if errorlevel 1 goto :fail

echo.
echo ============================================================
echo   Step 3/3  尝试安装 WSL2 运行时（失败不影响，重启后可重跑）
echo ============================================================
wsl.exe --install --no-distribution
wsl.exe --set-default-version 2

echo.
echo ============================================================
echo   完成。现在必须做两件事：
echo     1) 重启电脑（必须，功能要重启才生效）
echo     2) 重启后打开 Docker Desktop，等左下角引擎变绿
echo.
echo   重启后如果 Docker 还起不来，管理员 PowerShell 里跑一次：
echo     wsl --update
echo     wsl --set-default-version 2
echo ============================================================
pause
exit /b 0

:fail
echo.
echo  [X] 启用功能失败，错误码 %errorlevel%。
echo      可能是组策略/公司电脑限制，这种情况就用免 Docker 的本地方案：
echo        scripts\local_env.ps1 start
pause
exit /b 1
