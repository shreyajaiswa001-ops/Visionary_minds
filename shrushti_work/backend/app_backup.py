from flask import Flask, jsonify, request
from flask_cors import CORS
from pypdf import PdfReader
from io import BytesIO
from datetime import date, datetime
from difflib import SequenceMatcher
from pathlib import Path
import json, re, uuid

app = Flask(__name__)
CORS(app)
app.config['MAX_CONTENT_LENGTH'] = 10 * 1024 * 1024
BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / 'noticex_data.json'
CATEGORIES = ['Academic', 'Events', 'General', 'Examination', 'Placements', 'Scholarships']


def today_iso():
    return date.today().isoformat()


def load_store():
    if DATA_FILE.exists():
        try:
            data = json.loads(DATA_FILE.read_text(encoding='utf-8'))
            if isinstance(data, dict):
                data.setdefault('notices', [])
                data.setdefault('changes', [])
                return data
        except (json.JSONDecodeError, OSError):
            pass
    now = datetime.now().isoformat(timespec='seconds')
    data = {
        'notices': [
            {'id': 'seed-welcome', 'title': 'Welcome to NoticeX', 'description': 'Welcome to your student notice hub. Upload college notices to extract deadlines and action items.', 'category': 'General', 'deadline': None, 'analysis': analyze_notice('Welcome to your student notice hub. Upload college notices to extract deadlines and action items.'), 'created_at': now, 'updated_at': now, 'duplicate_match': False},
            {'id': 'seed-project', 'title': 'Project Submission Reminder', 'description': 'Students must submit their project before 27 October 2026. Please verify your final report and code before submission.', 'category': 'Academic', 'deadline': '2026-10-27', 'analysis': analyze_notice('Students must submit their project before 27 October 2026. Please verify your final report and code before submission.', '2026-10-27'), 'created_at': now, 'updated_at': now, 'duplicate_match': False},
            {'id': 'seed-event', 'title': 'Upcoming College Event', 'description': 'Register for the college workshop by 29 October 2026. Attend the session on time.', 'category': 'Events', 'deadline': '2026-10-29', 'analysis': analyze_notice('Register for the college workshop by 29 October 2026. Attend the session on time.', '2026-10-29'), 'created_at': now, 'updated_at': now, 'duplicate_match': False}
        ],
        'changes': []
    }
    DATA_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    return data


def save_store(data):
    DATA_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def normalize(text):
    return re.sub(r'[^a-z0-9]+', ' ', str(text or '').lower()).strip()


def suggest_category(text):
    value = str(text or '').lower()
    rules = [
        ('Examination', ['exam', 'examination', 'hall ticket', 'timetable', 'semester', 'viva', 'result']),
        ('Placements', ['placement', 'recruitment', 'job drive', 'company', 'aptitude test', 'internship interview']),
        ('Scholarships', ['scholarship', 'financial aid', 'fellowship', 'fee reimbursement']),
        ('Events', ['event', 'workshop', 'seminar', 'guest lecture', 'competition', 'fest', 'registration', 'hackathon']),
        ('Academic', ['assignment', 'project', 'submission', 'attendance', 'lecture', 'lab', 'course', 'academic']),
    ]
    for category, words in rules:
        if any(word in value for word in words):
            return category
    return 'General'


def parse_date_match(raw):
    raw = raw.strip()
    formats = [
        '%d %B %Y', '%d %b %Y', '%B %d, %Y', '%b %d, %Y',
        '%d-%m-%Y', '%d/%m/%Y', '%Y-%m-%d', '%d.%m.%Y',
        '%d-%m-%y', '%d/%m/%y'
    ]
    for fmt in formats:
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def extract_dates(text):
    patterns = [
        r'\b\d{4}-\d{1,2}-\d{1,2}\b',
        r'\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b',
        r'\b\d{1,2}\.\d{1,2}\.\d{2,4}\b',
        r'\b\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s+\d{4}\b',
        r'\b(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s+\d{1,2},?\s+\d{4}\b'
    ]
    matches = []
    seen = set()
    deadline_words = ('deadline', 'due', 'submit by', 'submission by', 'last date', 'register by', 'apply by', 'before', 'on or before', 'no later than', 'up to')
    for pattern in patterns:
        for match in re.finditer(pattern, text or '', re.I):
            raw = match.group(0)
            iso = parse_date_match(raw)
            if not iso or (iso, raw.lower()) in seen:
                continue
            seen.add((iso, raw.lower()))
            start, end = match.span()
            context = (text[max(0, start - 90):min(len(text), end + 90)]).replace('\n', ' ').strip()
            prefix = (text[max(0, start - 100):start]).lower()
            is_deadline = any(word in prefix or word in context.lower() for word in deadline_words)
            try:
                remaining = (date.fromisoformat(iso) - date.today()).days
            except ValueError:
                remaining = None
            matches.append({'date': iso, 'original_text': raw, 'context': context, 'is_deadline': is_deadline, 'days_remaining': remaining})
    matches.sort(key=lambda item: (item['date'], not item['is_deadline']))
    return matches


def extract_action_items(text):
    action_words = ('submit', 'register', 'apply', 'attend', 'complete', 'upload', 'bring', 'pay', 'report', 'fill', 'verify', 'contact', 'prepare', 'participate', 'collect', 'download', 'email', 'visit')
    items, seen = [], set()
    for sentence in re.split(r'(?<=[.!?])\s+|\n+', text or ''):
        sentence = re.sub(r'\s+', ' ', sentence).strip(' •\t-')
        if len(sentence) < 12 or len(sentence) > 280:
            continue
        low = sentence.lower()
        if any(word in low for word in action_words):
            key = normalize(sentence)
            if key and key not in seen:
                items.append(sentence)
                seen.add(key)
        if len(items) >= 10:
            break
    return items


def analyze_notice(text, supplied_deadline=None):
    text = str(text or '').strip()
    dates = extract_dates(text)
    deadlines = [item for item in dates if item['is_deadline']]
    if supplied_deadline and re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(supplied_deadline)):
        if not any(item['date'] == supplied_deadline for item in deadlines):
            try:
                remaining = (date.fromisoformat(supplied_deadline) - date.today()).days
            except ValueError:
                remaining = None
            deadlines.insert(0, {'date': supplied_deadline, 'original_text': supplied_deadline, 'context': 'Deadline selected during notice review', 'is_deadline': True, 'days_remaining': remaining})
    low = text.lower()
    urgent = ['urgent', 'immediately', 'mandatory', 'compulsory', 'final reminder', 'last date', 'must submit', 'without fail']
    medium = ['deadline', 'submit', 'registration', 'apply', 'exam', 'examination', 'important']
    soon = any(item.get('days_remaining') is not None and 0 <= item['days_remaining'] <= 3 for item in deadlines)
    if any(word in low for word in urgent) or soon:
        urgency = 'High'
        reason = 'Urgent wording or a deadline within the next three days was detected.'
    elif any(word in low for word in medium) or deadlines:
        urgency = 'Medium'
        reason = 'The notice contains an action, deadline, or important academic keyword.'
    else:
        urgency = 'Low'
        reason = 'No strong urgency terms or near-term deadlines were detected.'
    category = suggest_category(text)
    score = 0.55
    if dates: score += 0.12
    if deadlines: score += 0.12
    if extract_action_items(text): score += 0.10
    if len(text) > 100: score += 0.08
    confidence = round(min(score, 0.97), 2)
    return {
        'category': category, 'urgency': urgency, 'urgency_reason': reason,
        'detected_dates': dates, 'deadlines': deadlines,
        'action_items': extract_action_items(text),
        'confidence': confidence,
        'analysis_method': 'Rule-based text analysis (demo; not an ML/LLM model)'
    }


def similarity(a, b):
    a, b = normalize(a), normalize(b)
    if not a or not b: return 0.0
    return SequenceMatcher(None, a, b).ratio()


def notice_deadlines(notice):
    explicit = notice.get('deadline')
    if explicit:
        return [str(explicit)]
    analysis = notice.get('analysis') or {}
    return sorted({item.get('date') for item in analysis.get('deadlines', []) if item.get('date')})


def detect_changes(old_notice, new_description, new_analysis, supplied_deadline=None):
    old_analysis = old_notice.get('analysis') or {}
    old_deadlines = notice_deadlines(old_notice)
    new_deadlines = [str(supplied_deadline)] if supplied_deadline else sorted({item.get('date') for item in new_analysis.get('deadlines', []) if item.get('date')})
    changes = []
    if old_deadlines != new_deadlines and (old_deadlines or new_deadlines):
        changes.append({
            'change_type': 'deadline_changed', 'notice_id': old_notice.get('id'),
            'notice_title': old_notice.get('title'), 'old_deadlines': old_deadlines,
            'new_deadlines': new_deadlines,
            'message': f"Deadline changed from {', '.join(old_deadlines) or 'not detected'} to {', '.join(new_deadlines) or 'not detected'}.",
            'detected_at': datetime.now().isoformat(timespec='seconds')
        })
    old_text = normalize(old_notice.get('description', ''))
    new_text = normalize(new_description)
    if old_text and new_text and similarity(old_text, new_text) < 0.94 and old_text != new_text:
        changes.append({
            'change_type': 'instructions_updated', 'notice_id': old_notice.get('id'),
            'notice_title': old_notice.get('title'), 'old_deadlines': old_deadlines,
            'new_deadlines': new_deadlines,
            'message': 'The notice text differs from the previously saved version. Review the updated instructions.',
            'detected_at': datetime.now().isoformat(timespec='seconds')
        })
    return changes


def find_matching_notice(title, description, notices):
    best, best_score = None, 0.0
    title_key = normalize(title)
    for notice in notices:
        existing_key = normalize(notice.get('title'))
        score = similarity(title_key, existing_key)
        if title_key and title_key == existing_key:
            score = 1.0
        elif len(set(title_key.split()) & set(existing_key.split())) >= 2:
            score = max(score, 0.78)
        if score > best_score:
            best, best_score = notice, score
    return best if best_score >= 0.72 else None


@app.get('/')
def health():
    return jsonify({'status': 'ok', 'app': 'NoticeX', 'analysis_method': 'Rule-based demo analysis', 'features': ['PDF text extraction', 'category and urgency detection', 'deadline and action extraction', 'duplicate matching', 'deadline and instruction change history', 'persistent JSON storage']})

@app.get('/api/notices')
def get_notices():
    return jsonify(sorted(load_store()['notices'], key=lambda item: item.get('updated_at') or item.get('created_at') or '', reverse=True))

@app.get('/api/categories')
def get_categories():
    return jsonify(CATEGORIES)

@app.get('/api/notice-changes')
def get_notice_changes():
    return jsonify(load_store()['changes'][:100])

@app.post('/api/analyze-notice')
def analyze_route():
    payload = request.get_json(silent=True) or {}
    text = str(payload.get('text') or '').strip()
    if not text:
        return jsonify({'error': 'Please provide notice text to analyze.'}), 400
    analysis = analyze_notice(text, payload.get('deadline'))
    result = {'analysis': analysis}
    title = str(payload.get('title') or '').strip()
    if title:
        store = load_store()
        match = find_matching_notice(title, text, store['notices'])
        if match:
            result['possible_duplicate'] = True
            result['matched_notice'] = {'id': match.get('id'), 'title': match.get('title')}
            result['changes'] = detect_changes(match, text, analysis, payload.get('deadline'))
        else:
            result['possible_duplicate'] = False
    return jsonify(result)

@app.post('/api/notices')
def create_notice():
    payload = request.get_json(silent=True) or {}
    title = str(payload.get('title') or '').strip()
    description = str(payload.get('description') or '').strip()
    category = str(payload.get('category') or '').strip()
    deadline = str(payload.get('deadline') or '').strip() or None
    if not title or not description:
        return jsonify({'error': 'Title and notice content are required.'}), 400
    if category not in CATEGORIES:
        category = suggest_category(title + ' ' + description)
    if deadline:
        try: date.fromisoformat(deadline)
        except ValueError: return jsonify({'error': 'Deadline must be a valid YYYY-MM-DD date.'}), 400
    store = load_store()
    analysis = analyze_notice(description, deadline)
    analysis['category'] = category
    match = find_matching_notice(title, description, store['notices'])
    changes = []
    now = datetime.now().isoformat(timespec='seconds')
    if match:
        changes = detect_changes(match, description, analysis, deadline)
        updated = dict(match)
        updated.update({'title': title, 'description': description, 'category': category,
                        'deadline': deadline or (analysis['deadlines'][0]['date'] if analysis['deadlines'] else None),
                        'analysis': analysis, 'updated_at': now, 'duplicate_match': True})
        store['notices'] = [updated if item.get('id') == match.get('id') else item for item in store['notices']]
        notice = updated
    else:
        notice = {'id': str(uuid.uuid4()), 'title': title, 'description': description,
                  'category': category, 'deadline': deadline or (analysis['deadlines'][0]['date'] if analysis['deadlines'] else None),
                  'analysis': analysis, 'created_at': now, 'updated_at': now, 'duplicate_match': False}
        store['notices'].append(notice)
    for change in changes:
        change['notice_id'] = notice['id']
    if changes:
        store['changes'] = changes + store['changes']
    save_store(store)
    return jsonify({'notice': notice, 'analysis': analysis, 'changes': changes, 'possible_duplicate': bool(match)}), 201

@app.post('/api/upload-pdf')
def upload_pdf():
    if 'file' not in request.files:
        return jsonify({'error': 'Choose a PDF file to upload.'}), 400
    file = request.files['file']
    if not file.filename or not file.filename.lower().endswith('.pdf'):
        return jsonify({'error': 'Only PDF files are supported.'}), 400
    try:
        reader = PdfReader(BytesIO(file.read()))
        pages = []
        for page in reader.pages:
            try: pages.append(page.extract_text() or '')
            except Exception: pages.append('')
        extracted = '\n\n'.join(pages).strip()
    except Exception as exc:
        return jsonify({'error': f'Could not read this PDF. It may be damaged or password-protected. Details: {str(exc)[:120]}'}), 400
    if not extracted:
        return jsonify({'error': 'No readable text found. This may be a scanned/image-only PDF; OCR is not enabled in this demo. Please use a text-based PDF or paste the notice text manually.'}), 422
    analysis = analyze_notice(extracted)
    store = load_store()
    title = re.sub(r'\.pdf$', '', file.filename, flags=re.I).replace('_', ' ').replace('-', ' ').strip()
    match = find_matching_notice(title, extracted, store['notices'])
    response = {'extracted_text': extracted, 'page_count': len(reader.pages), 'analysis': analysis,
                'suggested_category': analysis['category'], 'possible_duplicate': bool(match)}
    if match:
        response['matched_notice'] = {'id': match.get('id'), 'title': match.get('title')}
        response['changes'] = detect_changes(match, extracted, analysis)
    return jsonify(response)

@app.errorhandler(413)
def too_large(_error):
    return jsonify({'error': 'The PDF is too large. Maximum upload size is 10 MB.'}), 413

if __name__ == '__main__':
    load_store()
    app.run(host='127.0.0.1', port=5000, debug=True)
