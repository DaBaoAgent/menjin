@echo off
rem menjin Python launcher (ASCII). Priority: MENJIN_PY env > known install paths > python on PATH
if defined MENJIN_PY set "PY=%MENJIN_PY%"
if defined PY goto run
if exist "C:\Users\20200\AppData\Local\Programs\Python\Python312\python.exe" set "PY=C:\Users\20200\AppData\Local\Programs\Python\Python312\python.exe"
if defined PY goto run
if exist "C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe" set "PY=C:\Users\Administrator\AppData\Local\Programs\Python\Python311\python.exe"
if defined PY goto run
if exist "C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe" set "PY=C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe"
if defined PY goto run
set "PY=python"
:run
"%PY%" %*