
import React, { useEffect, useState, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  Search,
  Send,
  Paperclip,
  Plus,
  RefreshCw,
  CheckCheck,
  FileText,
  MessageCircle
} from "lucide-react";
import "./styles.css";

const API = import.meta.env.VITE_API_BASE || "http://127.0.0.1:5001";

const groups = [
  ["AI & DS - Class Group", "AD", "mint"],
  ["Scholarship Updates", "SU", "purple"],
  ["Assignments", "AS", "orange"],
  ["Exam Cell", "EC", "blue"]
];

const seed = groups.map((g, i) => ({
  id: "seed" + i,
  group_name: g[0],
  sender: i === 3 ? "Exam Cell" : "Prof. Sharma",
  message: [
    "Welcome to the AI & DS class group. Please check notices regularly.",
    "Students must submit scholarship applications by 30 October 2026.",
    "Submit your assignment by 28 October 2026.",
    "The examination timetable will be shared soon."
  ][i],
  received_time: new Date().toISOString()
}));

function App() {
  const [active, setActive] = useState(groups[0][0]);
  const [messages, setMessages] = useState(seed);
  const [tasks, setTasks] = useState([]);
  const [text, setText] = useState("");
  const [search, setSearch] = useState("");
  const [sender, setSender] = useState("Student");
  const [connected, setConnected] = useState(false);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const messagesRef = useRef(null);

  async function load() {
    try {
      const [messageResponse, taskResponse] = await Promise.all([
        fetch(API + "/messages"),
        fetch(API + "/tasks")
      ]);

      if (!messageResponse.ok || !taskResponse.ok) {
        throw new Error("Could not load data");
      }

      const loadedMessages = await messageResponse.json();
      const loadedTasks = await taskResponse.json();

      setMessages(loadedMessages.length ? loadedMessages : seed);
      setTasks(loadedTasks);
      setConnected(true);
    } catch {
      setConnected(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  const shown = messages.filter(
    (m) =>
      m.group_name === active &&
      (!search ||
        `${m.sender} ${m.message}`
          .toLowerCase()
          .includes(search.toLowerCase()))
  );

  // Automatically move to the latest message.
  useEffect(() => {
    const container = messagesRef.current;

    if (container) {
      container.scrollTop = container.scrollHeight;
    }
  }, [shown.length, active]);

  async function send(e) {
    e.preventDefault();

    if (!text.trim()) return;

    const messageText = text.trim();
    const messageData = {
      group_name: active,
      sender,
      message: messageText
    };

    setText("");

    try {
      const response = await fetch(API + "/messages", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(messageData)
      });

      if (!response.ok) throw new Error("Message could not be saved");

      const savedMessage = await response.json();

      setMessages((previous) => [...previous, savedMessage]);
      setConnected(true);
      setNotice("");
    } catch {
      setMessages((previous) => [
        ...previous,
        {
          ...messageData,
          id: Date.now(),
          received_time: new Date().toISOString()
        }
      ]);

      setNotice("Backend unavailable. Message is local only.");
    }
  }

  async function upload(e) {
    const file = e.target.files?.[0];

    if (!file) return;

    const form = new FormData();
    form.append("file", file);
    form.append("group_name", active);
    form.append("sender", sender);

    setBusy(true);

    try {
      const response = await fetch(API + "/upload", {
        method: "POST",
        body: form
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.error || "Upload failed");
      }

      setMessages((previous) => [...previous, data.message]);
      setNotice(
        "File uploaded. AI processing must be connected separately."
      );
    } catch (error) {
      setNotice("Upload failed: " + error.message);
    } finally {
      setBusy(false);
      e.target.value = "";
    }
  }

  async function addTask() {
    const taskName = prompt("Task name");

    if (!taskName?.trim()) return;

    const dueDate =
      prompt("Deadline (YYYY-MM-DD, optional)") || null;

    try {
      const response = await fetch(API + "/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          task_name: taskName.trim(),
          due_date: dueDate
        })
      });

      if (!response.ok) throw new Error("Task could not be saved");

      // Parse the response before updating state.
      const newTask = await response.json();

      setTasks((previous) => [newTask, ...previous]);
      setNotice("Task added successfully.");
    } catch {
      setNotice("Could not save task. Is the backend running?");
    }
  }

  async function toggle(task) {
    try {
      const response = await fetch(
        `${API}/tasks/${task.id}/status`,
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            status:
              task.status === "Completed" ? "Pending" : "Completed"
          })
        }
      );

      if (!response.ok) throw new Error("Could not update task");

      const updatedTask = await response.json();

      setTasks((previous) =>
        previous.map((item) =>
          item.id === task.id ? updatedTask : item
        )
      );
    } catch {
      setNotice("Could not update task status.");
    }
  }

  const time = (value) => {
    const date = new Date(value);

    return isNaN(date)
      ? ""
      : date.toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit"
        });
  };

  const activeGroup = groups.find((group) => group[0] === active);

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="logo">
            N<span>.</span>
          </div>
          <div>
            <b>NoticeX</b>
            <small>DEMO MESSENGER</small>
          </div>
        </div>

        <div className={"connection " + (connected ? "online" : "offline")}>
          <i />
          {connected
            ? "Demo backend connected"
            : "Offline preview mode"}
        </div>

        <label className="section-label">
          MESSAGES <span>{groups.length}</span>
        </label>

        {groups.map(([name, initial, color]) => (
          <button
            key={name}
            className={"group " + (active === name ? "active" : "")}
            onClick={() => {
              setActive(name);
              setSearch("");
            }}
          >
            <span className={"avatar " + color}>{initial}</span>
            <span className="group-name">
              <b>{name}</b>
              <small>College notices and updates</small>
            </span>
          </button>
        ))}

        <div className="sidebar-bottom">
          <label className="section-label">DEMO CONTROLS</label>
          <small>Send messages as</small>

          <select
            value={sender}
            onChange={(e) => setSender(e.target.value)}
          >
            <option>Student</option>
            <option>Prof. Sharma</option>
            <option>Prof. Patil</option>
            <option>Exam Cell</option>
          </select>

          <p>
            Fictional demo only. Not connected to a real WhatsApp account.
          </p>
        </div>
      </aside>

      <main className="chat">
        <header>
          <span className={"avatar " + (activeGroup?.[2] || "mint")}>
            {activeGroup?.[1]}
          </span>

          <div className="chat-title">
            <b>{active}</b>
            <small>● Demo group · {shown.length} messages</small>
          </div>

          <label className="search">
            <Search size={16} />
            <input
              placeholder="Search messages"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </label>

          <button className="refresh" onClick={load} title="Refresh">
            <RefreshCw size={17} />
          </button>
        </header>

        {notice && (
          <button className="notice" onClick={() => setNotice("")}>
            {notice} ×
          </button>
        )}

        {/* This is the independently scrollable message area. */}
        <section className="messages" ref={messagesRef}>
          <div className="divider">DEMO CONVERSATION</div>

          {shown.map((message, index) => (
            <div
              className={
                "msg " + (message.sender === sender ? "mine" : "")
              }
              key={message.id || index}
            >
              {message.sender !== sender && (
                <span className="sender-icon">
                  {message.sender?.[0] || "?"}
                </span>
              )}

              <div className="bubble">
                <strong>{message.sender}</strong>
                <p>{message.message}</p>

                {message.attachment_name && (
                  <a
                    href={`${API}/uploads/${message.attachment_name}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    <FileText size={15} />
                    {message.attachment_name}
                  </a>
                )}

                <small>
                  {time(message.received_time)}
                  {message.sender === sender && (
                    <CheckCheck size={13} />
                  )}
                </small>
              </div>
            </div>
          ))}

          {!shown.length && (
            <div className="empty">
              <MessageCircle />
              <b>No messages found</b>
              <span>Try another search or send a message.</span>
            </div>
          )}
        </section>

        <form className="composer" onSubmit={send}>
          <label
            className="attach"
            title="Attach PDF, image or text"
          >
            <Paperclip />
            <input
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.txt"
              hidden
              onChange={upload}
              disabled={busy}
            />
          </label>

          <input
            className="message-input"
            placeholder="Write a demo message..."
            value={text}
            onChange={(e) => setText(e.target.value)}
          />

          <button className="send" disabled={!text.trim()}>
            <Send size={16} /> Send
          </button>
        </form>
      </main>

      <aside className="tasks">
        <div className="task-head">
          <div>
            <small>NOTICE INTELLIGENCE</small>
            <h2>Task tracker</h2>
          </div>

          <button onClick={addTask} title="Add task">
            <Plus />
          </button>
        </div>

        <p className="muted">Tasks saved in the demo backend.</p>

        <div className="stats">
          <div>
            <b>{tasks.length}</b>
            <small>Total</small>
          </div>
          <div>
            <b>
              {tasks.filter((task) => task.status !== "Completed").length}
            </b>
            <small>Pending</small>
          </div>
          <div>
            <b>
              {tasks.filter((task) => task.status === "Completed").length}
            </b>
            <small>Done</small>
          </div>
        </div>

        {tasks.map((task) => (
          <div
            className={
              "task " + (task.status === "Completed" ? "done" : "")
            }
            key={task.id}
          >
            <button onClick={() => toggle(task)}>
              {task.status === "Completed" ? (
                <CheckCheck />
              ) : (
                <span>○</span>
              )}
            </button>

            <div>
              <b>{task.task_name}</b>
              <small>
                {task.due_date
                  ? "Due " + task.due_date
                  : "No deadline set"}
              </small>
              <label>
                {task.priority || "Normal"} · {task.status}
              </label>
            </div>
          </div>
        ))}

        {!tasks.length && (
          <div className="empty task-empty">
            <FileText />
            <b>No saved tasks yet</b>
            <span>
              Use + to add a task. AI extraction is a separate integration
              step.
            </span>
          </div>
        )}

        <div className="integration">
          <b>Integration status</b>
          <p>
            Messenger and task tracker use the demo API. AI extraction
            and OCR need to be connected separately.
          </p>
        </div>

        <button className="refresh-tasks" onClick={load}>
          <RefreshCw size={14} /> Refresh data
        </button>
      </aside>
    </div>
  );
}

createRoot(document.getElementById("root")).render(<App />);
