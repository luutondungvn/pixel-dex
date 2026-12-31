@echo off
rem Pixel DeX launcher (console visible - useful for debugging).
setlocal
cd /d "%~dp0"
python "%~dp0pc\pixel_dex.py" %*
endlocal
