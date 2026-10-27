
import json
import urllib.request

data = {
    "group_name": "College Important Group",
    "message": "Tomorrow DBMS practical at 10 AM",
    "received_time": "2026-10-24 12:30"
}

json_data = json.dumps(data).encode("utf-8")

req = urllib.request.Request(
    "http://127.0.0.1:5000/messages",
    data=json_data,
    headers={"Content-Type": "application/json"},
    method="POST"
)

response = urllib.request.urlopen(req)
print(response.read().decode())
