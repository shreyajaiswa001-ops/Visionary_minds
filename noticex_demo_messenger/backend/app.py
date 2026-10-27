from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from pathlib import Path
from datetime import datetime
from werkzeug.utils import secure_filename
import sqlite3

BASE=Path(__file__).resolve().parent
DB=BASE/"noticex_demo.db"
UPLOADS=BASE/"uploads"
UPLOADS.mkdir(exist_ok=True)
app=Flask(__name__)
CORS(app)
app.config["MAX_CONTENT_LENGTH"]=10*1024*1024

def db():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c

def init_db():
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT,group_name TEXT,sender TEXT,message TEXT,received_time TEXT,attachment_name TEXT)")
        c.execute("CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY AUTOINCREMENT,message_id INTEGER,task_name TEXT,due_date TEXT,priority TEXT DEFAULT 'Normal',status TEXT DEFAULT 'Pending',created_at TEXT)")

@app.get("/")
def health(): return jsonify(status="ok",service="NoticeX demo backend")

@app.get("/messages")
def messages():
    group=request.args.get("group")
    with db() as c:
        rows=c.execute("SELECT * FROM messages"+(" WHERE group_name=?" if group else "")+" ORDER BY id",((group,) if group else ())).fetchall()
    return jsonify([dict(r) for r in rows])

@app.post("/messages")
def add_message():
    d=request.get_json(silent=True) or {}; msg=(d.get("message") or "").strip()
    if not msg: return jsonify(error="Message cannot be empty"),400
    vals=(d.get("group_name","General"),d.get("sender","Student"),msg,datetime.now().isoformat(timespec="seconds"))
    with db() as c:
        cur=c.execute("INSERT INTO messages(group_name,sender,message,received_time) VALUES(?,?,?,?)",vals)
        row=c.execute("SELECT * FROM messages WHERE id=?",(cur.lastrowid,)).fetchone()
    return jsonify(dict(row)),201

@app.post("/upload")
def upload():
    f=request.files.get("file")
    if not f or not f.filename: return jsonify(error="Choose a file first"),400
    name=secure_filename(f.filename)
    if "." not in name or name.rsplit(".",1)[1].lower() not in {"pdf","png","jpg","jpeg","txt"}:
        return jsonify(error="Allowed: PDF, PNG, JPG, JPEG, TXT"),400
    saved=datetime.now().strftime("%Y%m%d%H%M%S%f")+"_"+name
    f.save(UPLOADS/saved)
    group=request.form.get("group_name","General"); sender=request.form.get("sender","Student")
    with db() as c:
        cur=c.execute("INSERT INTO messages(group_name,sender,message,received_time,attachment_name) VALUES(?,?,?,?,?)",
          (group,sender,"Shared a file: "+name,datetime.now().isoformat(timespec="seconds"),saved))
        row=c.execute("SELECT * FROM messages WHERE id=?",(cur.lastrowid,)).fetchone()
    return jsonify(message=dict(row),filename=name),201

@app.get("/uploads/<path:name>")
def get_upload(name): return send_from_directory(UPLOADS,name,as_attachment=True)

@app.get("/tasks")
def tasks():
    with db() as c: rows=c.execute("SELECT * FROM tasks ORDER BY id DESC").fetchall()
    return jsonify([dict(r) for r in rows])

@app.post("/tasks")
def add_task():
    d=request.get_json(silent=True) or {}; name=(d.get("task_name") or "").strip()
    if not name: return jsonify(error="task_name is required"),400
    with db() as c:
        cur=c.execute("INSERT INTO tasks(message_id,task_name,due_date,priority,status,created_at) VALUES(?,?,?,?,?,?)",
          (d.get("message_id"),name,d.get("due_date"),d.get("priority","Normal"),"Pending",datetime.now().isoformat(timespec="seconds")))
        row=c.execute("SELECT * FROM tasks WHERE id=?",(cur.lastrowid,)).fetchone()
    return jsonify(dict(row)),201

@app.put("/tasks/<int:task_id>")
def update_task(task_id):
    d=request.get_json(silent=True) or {}
    with db() as c:
        old=c.execute("SELECT * FROM tasks WHERE id=?",(task_id,)).fetchone()
        if not old: return jsonify(error="Task not found"),404
        vals=(d.get("task_name",old["task_name"]),d.get("due_date",old["due_date"]),d.get("priority",old["priority"]),d.get("status",old["status"]),task_id)
        c.execute("UPDATE tasks SET task_name=?,due_date=?,priority=?,status=? WHERE id=?",vals)
        row=c.execute("SELECT * FROM tasks WHERE id=?",(task_id,)).fetchone()
    return jsonify(dict(row))

@app.put("/tasks/<int:task_id>/status")
def status(task_id):
    d=request.get_json(silent=True) or {}
    with db() as c:
        cur=c.execute("UPDATE tasks SET status=? WHERE id=?",(d.get("status","Pending"),task_id))
        if not cur.rowcount: return jsonify(error="Task not found"),404
        row=c.execute("SELECT * FROM tasks WHERE id=?",(task_id,)).fetchone()
    return jsonify(dict(row))

if __name__=="__main__":
    init_db()
    print("NoticeX demo backend: http://127.0.0.1:5001")
    app.run(host="127.0.0.1",port=5001,debug=True)
