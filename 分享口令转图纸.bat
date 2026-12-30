@echo off
chcp 65001 >nul
rem 双击这里启动图形界面（优先用打包好的 exe，没有就退回 python 脚本）
set "EXE=%~dp0dist_onedir\拼豆图纸导出\拼豆图纸导出.exe"
if exist "%EXE%" (
    start "" "%EXE%"
    exit /b
)
set "EXE2=%~dp0dist\拼豆图纸导出.exe"
if exist "%EXE2%" (
    start "" "%EXE2%"
    exit /b
)
echo ============================================
echo   拼个豆豆 分享口令 -^> 图纸（命令行模式）
echo ============================================
set /p TOKEN=请输入分享口令（HTAPP#...）: 
if "%TOKEN%"=="" (echo 没有输入口令 & pause & exit /b)
python "%~dp0share_to_blueprint.py" "%TOKEN%"
echo.
echo 已生成，按任意键退出。
pause
