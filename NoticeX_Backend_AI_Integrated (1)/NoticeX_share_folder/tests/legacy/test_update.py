
import requests

url = "http://127.0.0.1:5000/tasks/1"

data = {
    "task_name": "DBMS Practical - Updated",
    "due_date": "2026-10-30 10:00"
}

response = requests.put(url, json=data)

print("Status Code:", response.status_code)
print("Response:", response.json())

print("\nAll Tasks:")
tasks = requests.get("http://127.0.0.1:5000/tasks")
print(tasks.json())
