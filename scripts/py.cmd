@echo off
rem Video gate Python launcher: MENJIN_PY env var, else known local install paths
set "PY=%MENJIN_PY%"
if not defined PY if exist "C:\Users\20200\AppData\Local\Programs\Python\Python312\python.exe" set "PY=C:\Users\20200\AppData\Local\Programs\Python\Python312\python.exe"
if not defined PY if exist "C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe" set "PY=C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe"
if not defined PY set "PY=python"
"%PY%" %*
