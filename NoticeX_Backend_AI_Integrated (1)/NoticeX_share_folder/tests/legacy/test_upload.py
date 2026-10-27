
import requests
from pathlib import Path

url = "http://127.0.0.1:5000/upload"

file_path = Path(input("Enter PDF or image file path: ").strip().strip('"'))

if not file_path.is_file():
    print("File not found! Check the path.")
else:
    with file_path.open("rb") as file:
        response = requests.post(
            url,
            files={"file": (file_path.name, file)}
        )

    print("Status Code:", response.status_code)
    print("Response:", response.json())

