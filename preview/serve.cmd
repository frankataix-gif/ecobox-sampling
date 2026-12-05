@echo off
REM Local preview for the national road layer. Needs only python 3.
setlocal
cd /d "%~dp0.."
echo Serving %CD% on http://127.0.0.1:8099/preview/roads_viewer.html
echo Press Ctrl+C to stop.
start "" http://127.0.0.1:8099/preview/roads_viewer.html
py -3 -m http.server 8099 --bind 127.0.0.1
