@echo off
rem เปิดแผงควบคุม JamSpeaker
rem Web Serial ทำงานได้เฉพาะเมื่อหน้าเว็บมาจาก localhost หรือ https
rem สคริปต์นี้จึงเปิดเว็บเซิร์ฟเวอร์เล็ก ๆ ที่เครื่องตัวเองก่อน แล้วค่อยเปิดเบราว์เซอร์
cd /d "%~dp0"
start "" http://localhost:8777/index.html
echo กำลังเปิดแผงควบคุมที่ http://localhost:8777/index.html
echo ปิดหน้าต่างนี้เมื่อใช้งานเสร็จ
C:\Espressif\tools\python\v6.0.1\venv\Scripts\python.exe -m http.server 8777
