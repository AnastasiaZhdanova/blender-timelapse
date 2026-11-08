@echo off
rem Checkpoint A: starts Blender 5.1.2 with the isolated D: test profile and the spike probe.
rem Usage: manual_session.cmd [cube|sculpt_1m|sculpt_5m]   (default: cube)
set BLENDER_USER_RESOURCES=D:\TimelapseSpike\profile
set TEMP=D:\TimelapseSpike\tmp
set TMP=D:\TimelapseSpike\tmp
set SCENE=%1
if "%SCENE%"=="" set SCENE=cube
copy /Y "D:\TimelapseSpike\scenes\%SCENE%.blend" "D:\TimelapseSpike\scenes\manual_%SCENE%.blend" >nul
"D:\Blender\5\blender.exe" "D:\TimelapseSpike\scenes\manual_%SCENE%.blend" --python "%~dp0manual_session.py"
