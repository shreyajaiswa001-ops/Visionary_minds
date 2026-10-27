# NoticeX — Central Project Workspace

**NoticeX:** *Never miss what matters.*  
College announcement intelligence, actionable task extraction, deadline change detection across circulars/messages, and reminder rescheduling.

---

## 📁 Project Structure

```text
NoticeX_share_folder/
│
├── app.py                  <-- MAIN BACKEND SERVER (Run this!)
├── database.py             <-- Database layer & automatic SQLite migrations
├── reminder.py             <-- Dynamic reminder scheduler & alert dispatcher
├── requirements.txt        <-- Python package requirements
├── API_CONTRACT.md         <-- Complete API guide for Srushti's Frontend
├── noticex.db              <-- SQLite database
│
├── ai/                     <-- Core AI Intelligence Engine
│   ├── __init__.py
│   ├── ocr_engine.py       <-- PyMuPDF PDF circular parser & Image OCR
│   ├── extractor.py        <-- Notice parser (tasks, deadlines, priority, docs)
│   └── matcher.py          <-- Semantic matching, deadline updates & conflict detection
│
├── uploads/                <-- Stored PDF circulars, images, and attachments
│
├── frontend/               <-- RESERVED: Place Srushti's React Web App here!
│
├── tools/                  <-- Handy CLI utilities
│   ├── view_tasks.py       <-- Display all live tasks & deadline change audit trail
│   └── view_messages.py    <-- Display received college messages
│
└── tests/                  <-- Test Suites
    ├── test_full_workflow.py <-- Automated 8-step complete pipeline test
    └── legacy/             <-- Pranjal's original individual test scripts
```

---

## 🚀 How to Run

### 1. Start the NoticeX Backend
```powershell
python app.py
```
*Runs on `http://127.0.0.1:5000`*

### 2. View Tasks & Deadline Changes in Real-Time
```powershell
python tools/view_tasks.py
```

### 3. Run the Automated Test Suite
```powershell
python tests/test_full_workflow.py
```

---

## 🔗 Connected Supporting Apps
* **NoticeX Demo Messenger (WhatsApp-Style Demo App):**  
  Located at: `C:\Users\HP\Downloads\NoticeX_Demo_Messenger\noticex_demo_messenger`
  * Backend: `python app.py` (port 5001)
  * Frontend: `npm run dev` (port 5173)
