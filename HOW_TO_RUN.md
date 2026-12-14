# Running NoticeX on another Windows PC

Share the **whole `ParentFolder`**, not only `run_all.bat`. The folder must keep this structure:

```text
ParentFolder/
├── run_all.bat
├── setup_once.bat
├── stop_all.bat
├── NoticeX_Backend_AI_Integrated (1)/
├── noticex_demo_messenger/
└── shrushti_work/
```

You can leave out `.venv/`, `node_modules/`, `__pycache__/` and `.git/` when sending the folder. `setup_once.bat` will recreate the dependencies.

## Requirements on your friend's PC

- Windows 10 or 11
- Python 3.12 or newer (3.13 is used here)
- Node.js 22 LTS or newer
- Internet access for the first setup

Check in Command Prompt:

```bat
python --version
node --version
npm --version
```

If Python or Node is missing, install them first:

- Python: https://www.python.org/downloads/  
  During installation, tick **Add Python to PATH**.
- Node.js: https://nodejs.org/

## First time only

1. Extract the ZIP first, then copy the folder to any location, for example:

   ```text
   C:\Users\HerName\Desktop\ParentFolder
   ```

   Do not try to run the `.bat` files from inside the ZIP preview. Use a writable
   location such as Desktop or Documents, not `C:\Program Files`.

2. Double-click:

   ```text
   setup_once.bat
   ```

   This creates `.venv`, installs Python packages, and runs `npm install` for both frontends. It may take a few minutes the first time.

3. Double-click:

   ```text
   run_all.bat
   ```

   `run_all.bat` also runs setup automatically if `.venv` or `node_modules` is missing.

## Open the app

After `run_all.bat` shows **NoticeX is running**:

- Demo Messenger: http://localhost:5173
- NoticeX Dashboard: http://localhost:5174

Keep the four service windows open. Closing them stops that service.

## Stop everything

Double-click:

```text
stop_all.bat
```

This closes the backend on ports `5000`/`5001` and the frontends on `5173`/`5174`.

## Notification permission

The first time, allow notifications when the browser asks. In Microsoft Edge:

1. Open `http://localhost:5174`.
2. Click the lock/site-settings icon.
3. Set **Notifications** to **Allow**.
4. Reload the page.
5. Click **Enable background notifications** on the NoticeX banner.

If Edge keeps suppressing the prompt, reset the site permissions or use a clean browser profile.

## Common problems

### Windows blocks the downloaded `.bat` file

If Windows says the file came from another computer, right-click the ZIP before
extracting and select **Properties → Unblock**, or run:

```powershell
Unblock-File .\run_all.bat
Unblock-File .\setup_once.bat
```

### “Python was not found”

Install Python and tick **Add Python to PATH**, then reopen Command Prompt and run `setup_once.bat` again.

### “Node.js or npm was not found”

Install Node.js from https://nodejs.org/ and reopen Command Prompt.

### “Port 5000/5001/5173/5174 is already in use”

This usually means an older NoticeX instance is still running. `run_all.bat`
now detects this after setup and asks:

```text
Stop them and restart NoticeX? [Y/N]
```

Press **Y** to stop the old services and start fresh terminals. Press **N** if
you want to keep the existing instance running.

You can also close the old service windows manually, or run `stop_all.bat`,
then run `run_all.bat` again. Do not start two copies at the same time.

### The page opens but shows no data

Make sure the **AI Backend (:5000)** window is still open and says it is running. Then refresh the browser.

### Notifications do not appear when the tab is closed

This needs browser notification permission, a saved push subscription, and Windows notifications enabled. The application can show in-app alerts without those, but closed-tab alerts require them.

### “This app only has Windows batch files”

`run_all.bat`, `setup_once.bat` and `stop_all.bat` are Windows scripts. On macOS or Linux, start the four services manually with Python/Node instead.

## Notes about data and keys

- `noticex.db` contains the current messages, notices and tasks. Include it if you want your friend to see the existing data.
- If `vapid_private.pem` / `vapid_public.pem` are missing, the backend generates new Web Push keys on first start.
- Do not publish the VAPID **private** key publicly. It is only for this demo.
