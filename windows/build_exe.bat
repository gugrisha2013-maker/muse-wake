@echo off
rem Сборка MuseWake.exe (запускать на Windows или в CI)
python -m pip install -r requirements.txt
python -m PyInstaller --onefile --noconsole --name MuseWake --collect-all vosk muse_wake.py
echo Готово: dist\MuseWake.exe
