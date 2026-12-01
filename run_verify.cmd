@echo off
setlocal
set PY="C:\Users\BENJAMIN LIBO\AppData\Local\Python\pythoncore-3.14-64\python.exe"
%PY% -m py_compile main.py speech_queue.py tests\test_speech_queue.py
%PY% tests\test_speech_queue.py
