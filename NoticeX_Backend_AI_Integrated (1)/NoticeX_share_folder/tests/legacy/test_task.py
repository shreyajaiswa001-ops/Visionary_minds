
import json
import urllib.request

data = {
    "message_id": 1,
    "task_name": "DBMS Practical",
    "due_date": "2026-10-25 10:00"
}

json_data = json.dumps(data).encode("utf-8")

req = urllib.request.Request(
    "http://127.0.0.1:5000/tasks",
    data=json_data,
    headers={"Content-Type": "application/json"},
    method="POST"
)

response = urllib.request.urlopen(req)

print(response.read().decode())
