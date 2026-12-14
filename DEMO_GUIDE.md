# NoticeX: Judge Presentation & Demo Guide

This guide walks you through starting the system, testing it, and presenting the 3-minute winning demo to judges.

---

## 1. How to Start Everything (Every Time)

Whenever you close everything, restart your PC, or need to show the judges:

1. Open folder: `C:\Users\HP\Desktop\ParentFolder`
2. **First time only:** double-click `setup_once.bat` to install Python and Node dependencies.
3. **Double-click `run_all.bat`**
4. That's it! It automatically starts:
   - **AI Core Backend** on `http://127.0.0.1:5000`
   - **Demo Messenger Backend** on `http://127.0.0.1:5001`
   - **Demo Messenger UI** on `http://localhost:5173`
   - **Srushti Main Dashboard UI** on `http://localhost:5174`

When you are done testing, double-click **`stop_all.bat`** to cleanly close everything.

---

## 2. Browser Setup for the Judges

Open your browser and split the screen side-by-side:
- **Left half of screen:** `http://localhost:5173` *(Demo WhatsApp Messenger)*
- **Right half of screen:** `http://localhost:5174` *(Srushti's Main NoticeX Hub)*

---

## 3. The 3-Minute Live Demo Flow

### Step A: The Problem (15 seconds)
> *"Judges, college WhatsApp groups are chaotic. Teachers post circulars and deadlines mixed in between chat messages. Later, teachers extend deadlines in casual messages, and students miss them. NoticeX solves this with automated AI notice extraction, deadline update tracking, and conflict detection."*

### Step B: Post a Notice in the Simulated Messenger (45 seconds)
1. On the **Left Screen** (`http://localhost:5173` - Demo Messenger):
   - Select group: **"AI & DS - Class Group"** (or Scholarship Updates).
   - Change sender to **"Prof. Sharma"**.
   - Type and send this notice message:
     ```text
     Attention students: Submit your DBMS assignment report by 30 October 2026. Submission is mandatory in Lab 3 with your college ID card.
     ```
2. **Watch the live reaction:**
   - In the left window's right-hand panel, click the **"⚡ AI Tasks"** tab. Within 2-3 seconds, you'll see:
     - **Task:** `Submit DBMS Assignment`
     - **Due:** `2026-10-30 17:00`
     - **Priority:** `Important`
   - On the **Right Screen** (`http://localhost:5174` - Srushti's Dashboard):
     - Click **"↻"** in the top-right navbar.
     - Go to **"All Notices"** or **"Dashboard"** to show the judges the structured notice, deadline breakdown, and suggested action items!

### Step C: The Killer Feature — Deadline Update (45 seconds)
> *"Now here is what traditional apps cannot do: what happens when a teacher extends a deadline?"*

1. On the **Left Screen** in the same group chat, send this update message:
   ```text
   UPDATE: The deadline for DBMS assignment submission has been extended to 5 November 2026.
   ```
2. **Watch NoticeX handle the update intelligently:**
   - The AI identifies this refers to the *existing* DBMS assignment instead of creating a duplicate cluttering task.
   - The deadline updates automatically from `30 October` to `5 November`.
   - On Srushti's dashboard under **"Detected notice updates"**, it displays:
     - *Change type:* `Deadline changed`
     - *Previous deadline:* `2026-10-30`
     - *New deadline:* `2026-11-05`
     - *Full audit traceability log preserved in the database.*

### Step D: Notifications (30 seconds)
1. On Srushti's Dashboard (`http://localhost:5174`):
   - Click **"My Tasks"** in the sidebar.
   - Click **"Enable reminders"** in the top-right button.
   - Click **"Allow"** when the browser asks for permission.
   - Point out to judges:
     > *"NoticeX integrates both in-tab reminder timers and a background Service Worker (`/sw.js`) so urgent notices and approaching deadlines alert students on their Windows desktop!"*

---

## 4. Verification Check Before Presentation

Whenever you want to quickly verify that all 22 integration checks are passing:
```powershell
cd "C:\Users\HP\Desktop\ParentFolder"
python e2e_test.py
```
It prints `22/22 passed | 0 failed`.
