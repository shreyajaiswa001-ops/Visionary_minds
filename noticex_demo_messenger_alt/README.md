# NoticeX WhatsApp-style Demo Messenger

A recreated, fictional WhatsApp-inspired demo messenger for testing NoticeX. It does not connect to a real WhatsApp account or fetch actual WhatsApp messages.

## Start backend (PowerShell terminal 1)
```powershell
cd "$HOME\Downloads\NoticeX_WhatsApp_Style_Update\noticex_demo_messenger\backend"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```
Backend: http://127.0.0.1:5001

If activation is blocked, use `python -m pip install -r requirements.txt` and then `python app.py`.

## Start frontend (PowerShell terminal 2)
```powershell
cd "$HOME\Downloads\NoticeX_WhatsApp_Style_Update\noticex_demo_messenger\frontend"
npm install
npm run dev
```
Open the local URL printed by Vite, normally http://127.0.0.1:5173.

Includes group chat UI, message search, send message, file upload, SQLite persistence, task tracker and status updates. AI extraction/OCR/deadline-change detection must be connected separately.
