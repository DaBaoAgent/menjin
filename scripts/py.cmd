@echo off
rem 视频门禁 Python 启动器：优先 MENJIN_PY 环境变量，其次按本机已知安装路径自动选择
set "PY=%MENJIN_PY%"
if not defined PY if exist "C:\Users\20200\AppData\Local\Programs\Python\Python312\python.exe" set "PY=C:\Users\20200\AppData\Local\Programs\Python\Python312\python.exe"
if not defined PY if exist "C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe" set "PY=C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe"
if not defined PY set "PY=python"
"%PY%" %*
