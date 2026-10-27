
import json
import urllib.request

task_id = 1

data = {
    "status": "Completed"
}

req = urllib.request.Request(
    f"http://127.0.0.1:5000/tasks/{task_id}/status",
    data=json.dumps(data).encode("utf-8"),
    headers={"Content-Type": "application/json"},
    method="PUT"
)

response = urllib.request.urlopen(req)

print(response.read().decode())
