import requests, time, sys

sys.stdout.reconfigure(encoding='utf-8')

DEMO = 'http://127.0.0.1:5001'
AI   = 'http://127.0.0.1:5000'

results = {'pass': 0, 'fail': 0}

def check(label, ok, detail=''):
    status = '[PASS]' if ok else '[FAIL]'
    print(f'{status}  {label}')
    if not ok and detail:
        print(f'       -> {detail}')
    results['pass' if ok else 'fail'] += 1
    return ok

print()
print('='*55)
print('  NoticeX End-to-End Integration Test')
print('='*55)

# ── 1. Health checks ──────────────────────────
print('\n[1] Backend Health')
r = requests.get(AI + '/', timeout=5)
check('AI backend alive (port 5000)', r.status_code == 200)

r = requests.get(DEMO + '/', timeout=5)
check('Demo backend alive (port 5001)', r.status_code == 200)

r = requests.get(DEMO + '/ai-status', timeout=5)
data = r.json()
check('Demo backend can reach AI backend', data.get('connected') == True)

# ── 2. Send notice through demo messenger ─────
print('\n[2] Demo Messenger -> AI Pipeline')
notice_text = (
    'INTEGRATION TEST: All students must submit scholarship documents '
    'by 5 November 2026. Bring income certificate and bonafide certificate.'
)
r = requests.post(DEMO + '/messages', json={
    'group_name': 'Scholarship Updates',
    'sender': 'Prof. Sharma',
    'message': notice_text
}, timeout=8)
check('POST /messages to demo backend (5001)', r.status_code == 201)
msg_id = r.json().get('id')
check('Demo message saved with ID', bool(msg_id))

# Wait for background forwarding thread
time.sleep(3)

# ── 3. Verify demo backend stored message ─────
r = requests.get(DEMO + '/messages', timeout=5)
msgs = r.json()
found_in_demo = any('scholarship' in m.get('message', '').lower() for m in msgs)
check('Message visible in demo backend', found_in_demo)

# ── 4. Verify AI extracted a task ─────────────
r = requests.get(AI + '/tasks', timeout=5)
tasks = r.json()
check('AI /tasks returns a list', isinstance(tasks, list))

ai_task = None
for t in tasks:
    name = (t.get('task_name') or '').lower()
    if 'scholar' in name or 'document' in name or 'bonafide' in name:
        ai_task = t
        break

check('AI extracted scholarship task', bool(ai_task))

if ai_task:
    check('Extracted task has due_date', bool(ai_task.get('due_date')))
    check('Extracted task has priority', bool(ai_task.get('priority')))
    check('Extracted task status = Pending', ai_task.get('status') == 'Pending')
    task_name = ai_task.get('task_name', '?')
    print(f'       task_name : {task_name}')
    print(f'       due_date  : {ai_task.get("due_date")}')
    print(f'       priority  : {ai_task.get("priority")}')

# ── 5. Srushti Dashboard APIs ─────────────────
print('\n[3] Srushti UI APIs (port 5000)')
for endpoint in ['/api/stats', '/api/notices', '/api/notice-changes', '/api/categories', '/api/conflicts', '/api/reminders']:
    r = requests.get(AI + endpoint, timeout=5)
    check(f'GET {endpoint}', r.status_code == 200)

stats = requests.get(AI + '/api/stats', timeout=5).json()
check('Stats: total_tasks > 0', stats.get('total_tasks', 0) > 0)

# ── 6. Deadline change test ───────────────────
print('\n[4] Deadline Change Detection')
r = requests.post(DEMO + '/messages', json={
    'group_name': 'Scholarship Updates',
    'sender': 'Prof. Sharma',
    'message': 'UPDATE: Scholarship document deadline extended to 10 November 2026.'
}, timeout=8)
check('Deadline-change message sent to demo backend', r.status_code == 201)
time.sleep(3)

if ai_task:
    r = requests.get(AI + f'/api/tasks/{ai_task["id"]}/history', timeout=5)
    check('Task change history accessible', r.status_code == 200)
    history = r.json()
    check('History is a list', isinstance(history, list))

# ── 7. File upload test ───────────────────────
print('\n[5] File Upload')
import io
fake_pdf = b'%PDF-1.4 1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj 3 0 obj<</Type/Page/MediaBox[0 0 3 3]>>endobj xref 0 4 0000000000 65535 f 0000000009 00000 n 0000000058 00000 n 0000000115 00000 n trailer<</Size 4/Root 1 0 R>>startxref 190 %%EOF'
r = requests.post(
    DEMO + '/upload',
    files={'file': ('test_notice.pdf', io.BytesIO(fake_pdf), 'application/pdf')},
    data={'group_name': 'Assignments', 'sender': 'Prof. Patil'},
    timeout=10
)
check('POST /upload to demo backend', r.status_code == 201)

# ── Results ───────────────────────────────────
total = results['pass'] + results['fail']
print()
print('='*55)
print(f'  Results: {results["pass"]}/{total} passed  |  {results["fail"]} failed')
print('='*55)
print()
if results['fail'] > 0:
    sys.exit(1)
