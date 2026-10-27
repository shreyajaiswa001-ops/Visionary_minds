from flask import Flask, jsonify, request
from flask_cors import CORS
from pypdf import PdfReader
from io import BytesIO
from datetime import date, datetime
from pathlib import Path
from difflib import SequenceMatcher
import json
import re
import uuid

app = Flask(__name__)
CORS(app)
app.config['MAX_CONTENT_LENGTH'] = 10 * 1024 * 1024
DATA_FILE = Path(__file__).with_name('noticex_data.json')
CATEGORIES = ['Academic', 'Events', 'General', 'Examination', 'Placements', 'Scholarships']
DATE_PATTERNS = [
    r'\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b',
    r'\b\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{4}\b',
    r'\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2},?\s+\d{4}\b'
]
MONTHS = {m.lower(): i for i, m in enumerate(['January','February','March','April','May','June','July','August','September','October','November','December'], 1)}


def now_iso():
    return datetime.now().isoformat(timespec='seconds')


def load_store():
    if not DATA_FILE.exists():
        return {'notices': [], 'changes': []}
    try:
        with DATA_FILE.open('r', encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, list):
            return {'notices': data, 'changes': []}
        if not isinstance(data, dict):
            return {'notices': [], 'changes': []}
        notices = data.get('notices', [])
        changes = data.get('changes', [])
        return {'notices': notices if isinstance(notices, list) else [], 'changes': changes if isinstance(changes, list) else []}
    except (OSError, json.JSONDecodeError):
        # Do not overwrite a damaged file automatically; backups are the recovery path.
        app.logger.exception('Could not read NoticeX data file')
        return {'notices': [], 'changes': []}


def save_store(store):
    temp_file = DATA_FILE.with_suffix('.tmp')
    with temp_file.open('w', encoding='utf-8') as f:
        json.dump(store, f, indent=2, ensure_ascii=False)
    temp_file.replace(DATA_FILE)


def normalize_text(value):
    return re.sub(r'[^a-z0-9]+', ' ', str(value or '').lower()).strip()


def title_similarity(a, b):
    a_norm, b_norm = normalize_text(a), normalize_text(b)
    if not a_norm or not b_norm:
        return 0.0
    return SequenceMatcher(None, a_norm, b_norm).ratio()


def parse_date(raw):
    raw = raw.strip().replace(',', '')
    for fmt in ('%d/%m/%Y', '%d-%m-%Y', '%m/%d/%Y', '%m-%d-%Y', '%d/%m/%y', '%d-%m-%y', '%d %B %Y', '%d %b %Y', '%B %d %Y', '%b %d %Y'):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            pass
    return None


def extract_dates(text):
    found = []
    seen = set()
    deadline_words = ('deadline', 'due', 'submit by', 'submission', 'last date', 'register by', 'before', 'on or before', 'no later than', 'till', 'until')
    for pattern in DATE_PATTERNS:
        for match in re.finditer(pattern, text or '', flags=re.IGNORECASE):
            raw = match.group(0)
            parsed = parse_date(raw)
            if not parsed:
                # Handle month-name matches with optional comma and flexible spaces.
                cleaned = re.sub(r'\s+', ' ', raw.replace(',', ' ')).strip()
                parsed = parse_date(cleaned)
            if not parsed:
                continue
            iso = parsed.isoformat()
            if iso in seen:
                continue
            seen.add(iso)
            start = max(0, match.start() - 100)
            end = min(len(text), match.end() + 100)
            context = (text or '')[start:end].strip()
            is_deadline = any(word in context.lower() for word in deadline_words)
            found.append({
                'date': iso,
                'original_text': raw,
                'context': context,
                'is_deadline': is_deadline,
                'days_remaining': (parsed - date.today()).days
            })
    found.sort(key=lambda item: item['date'])
    return found


def suggest_category(text):
    lower = (text or '').lower()
    mapping = {
        'Examination': ['exam', 'examination', 'hall ticket', 'timetable', 'semester', 'result', 'assessment'],
        'Placements': ['placement', 'campus drive', 'recruitment', 'job', 'company', 'interview', 'aptitude test'],
        'Scholarships': ['scholarship', 'financial aid', 'fellowship', 'stipend'],
        'Events': ['event', 'workshop', 'seminar', 'guest lecture', 'competition', 'fest', 'webinar', 'register'],
        'Academic': ['assignment', 'project', 'submit', 'submission', 'practical', 'lab', 'course', 'attendance', 'academic']
    }
    for category, keywords in mapping.items():
        if any(word in lower for word in keywords):
            return category
    return 'General'


def extract_action_items(text):
    actions = []
    action_words = ('submit', 'complete', 'register', 'attend', 'bring', 'upload', 'download', 'verify', 'contact', 'pay', 'apply', 'prepare', 'report', 'visit', 'collect', 'fill', 'check', 'join')
    for sentence in re.split(r'(?<=[.!?])\s+|\n+', text or ''):
        sentence = re.sub(r'\s+', ' ', sentence).strip(' -•\t')
        if len(sentence) >= 12 and any(word in sentence.lower() for word in action_words):
            if sentence not in actions:
                actions.append(sentence[:350])
        if len(actions) >= 10:
            break
    return actions


def analyze_notice(text):
    text = str(text or '').strip()
    detected_dates = extract_dates(text)
    deadlines = [item for item in detected_dates if item['is_deadline']]
    actions = extract_action_items(text)
    lower = text.lower()
    urgent_words = ['urgent', 'immediately', 'asap', 'final warning', 'mandatory', 'last date', 'deadline']
    near_deadline = any(0 <= item['days_remaining'] <= 3 for item in deadlines)
    if any(word in lower for word in urgent_words) or near_deadline:
        urgency, reason = 'High', 'Urgent wording or a deadline within the next three days was detected.'
    elif deadlines or actions:
        urgency, reason = 'Medium', 'The notice contains an action, deadline, or important academic keyword.'
    else:
        urgency, reason = 'Low', 'No urgent wording or clear near-term deadline was detected.'
    confidence = 0.55
    if len(text) > 80:
        confidence += 0.08
    if detected_dates:
        confidence += 0.12
    if actions:
        confidence += 0.10
    if any(word in lower for word in urgent_words):
        confidence += 0.08
    return {
        'category': suggest_category(text),
        'urgency': urgency,
        'urgency_reason': reason,
        'detected_dates': detected_dates,
        'deadlines': deadlines,
        'action_items': actions,
        'confidence': round(min(confidence, 0.95), 2),
        'analysis_method': 'Rule-based text analysis (demo; not an ML/LLM model)'
    }


def deadlines_for(notice):
    analysis = notice.get('analysis') or {}
    values = set()
    for item in analysis.get('deadlines', []) or []:
        if item.get('date'):
            values.add(item['date'])
    if notice.get('deadline'):
        values.add(str(notice['deadline'])[:10])
    return values


def find_related_notice(store, title, description):
    combined = normalize_text(title + ' ' + description[:180])
    best, best_score = None, 0.0
    for notice in store['notices']:
        score = title_similarity(title, notice.get('title', ''))
        existing = normalize_text(notice.get('title', '') + ' ' + str(notice.get('description', ''))[:180])
        words_a, words_b = set(combined.split()), set(existing.split())
        overlap = len(words_a & words_b) / max(1, len(words_a | words_b))
        score = max(score, overlap)
        if score > best_score:
            best, best_score = notice, score
    return best if best_score >= 0.62 else None


def add_change(store, notice_id, title, change_type, old_value, new_value, details):
    change = {
        'id': str(uuid.uuid4()), 'notice_id': notice_id, 'title': title,
        'type': change_type, 'change_type': change_type,
        'old_value': old_value, 'new_value': new_value,
        'details': details, 'created_at': now_iso()
    }
    store['changes'].insert(0, change)
    store['changes'] = store['changes'][:200]
    return change


@app.get('/')
def health():
    return jsonify({'status': 'ok', 'app': 'NoticeX', 'message': 'NoticeX backend is running', 'features': ['notice analysis', 'date and action extraction', 'PDF text extraction', 'duplicate matching', 'deadline-change history', 'persistent JSON storage']})


@app.get('/api/categories')
def get_categories():
    return jsonify({'categories': CATEGORIES})


@app.get('/api/notices')
def get_notices():
    store = load_store()
    return jsonify({'notices': store['notices']})


@app.get('/api/notice-changes')
def get_notice_changes():
    store = load_store()
    return jsonify({'changes': store['changes']})


@app.post('/api/analyze-notice')
def analyze_text_route():
    payload = request.get_json(silent=True) or {}
    text = str(payload.get('text') or payload.get('description') or '').strip()
    if not text:
        return jsonify({'error': 'Please provide notice text to analyze.'}), 400
    analysis = analyze_notice(text)
    title = str(payload.get('title') or '').strip()
    related = None
    potential_changes = []
    if title:
        store = load_store()
        related = find_related_notice(store, title, text)
        if related:
            old_deadlines, new_deadlines = deadlines_for(related), {d['date'] for d in analysis['deadlines']}
            if old_deadlines != new_deadlines and (old_deadlines or new_deadlines):
                potential_changes.append({'type': 'deadline_changed', 'old_value': sorted(old_deadlines), 'new_value': sorted(new_deadlines), 'details': 'A possible deadline change was detected. Confirm against the original notice.'})
    return jsonify({**analysis, 'analysis': analysis, 'related_notice_id': related.get('id') if related else None, 'potential_changes': potential_changes})


@app.post('/api/upload-pdf')
def upload_pdf():
    uploaded = request.files.get('file')
    if not uploaded:
        return jsonify({'error': 'Choose a PDF file first.'}), 400
    if not uploaded.filename.lower().endswith('.pdf'):
        return jsonify({'error': 'Only PDF files are supported.'}), 400
    try:
        reader = PdfReader(BytesIO(uploaded.read()))
        extracted_text = '\n'.join((page.extract_text() or '') for page in reader.pages).strip()
    except Exception as exc:
        return jsonify({'error': f'Could not read this PDF: {str(exc)}'}), 400
    if not extracted_text:
        return jsonify({'error': 'No readable text found. This PDF may be scanned; OCR is not enabled in this demo.'}), 422
    analysis = analyze_notice(extracted_text)
    stem = Path(uploaded.filename).stem.replace('_', ' ').replace('-', ' ').strip()
    title = stem or 'Uploaded Notice'
    return jsonify({'text': extracted_text, 'extracted_text': extracted_text, 'title': title, 'analysis': analysis, **analysis})


@app.post('/api/notices')
def create_notice():
    payload = request.get_json(silent=True) or {}
    title = str(payload.get('title') or '').strip()
    description = str(payload.get('description') or payload.get('text') or '').strip()
    category = str(payload.get('category') or '').strip()
    deadline = payload.get('deadline') or None
    if not title:
        return jsonify({'error': 'Notice title is required.'}), 400
    if not description:
        return jsonify({'error': 'Notice description is required.'}), 400
    if category not in CATEGORIES:
        category = suggest_category(title + ' ' + description)
    analysis = analyze_notice(description)
    analysis['category'] = category
    if deadline:
        try:
            deadline = date.fromisoformat(str(deadline)[:10]).isoformat()
            deadline_item = {'date': deadline, 'original_text': 'Selected deadline', 'context': description[:250], 'is_deadline': True, 'days_remaining': (date.fromisoformat(deadline) - date.today()).days}
            analysis['deadlines'] = [item for item in analysis.get('deadlines', []) if item.get('date') != deadline]
            analysis['deadlines'].insert(0, deadline_item)
            analysis['detected_dates'] = [item for item in analysis.get('detected_dates', []) if item.get('date') != deadline]
            analysis['detected_dates'].insert(0, deadline_item)
        except ValueError:
            return jsonify({'error': 'Deadline must be a valid date in YYYY-MM-DD format.'}), 400
    store = load_store()
    norm_title, norm_description = normalize_text(title), normalize_text(description)
    for existing in store['notices']:
        same_title = normalize_text(existing.get('title', '')) == norm_title
        same_text = normalize_text(existing.get('description', '')) == norm_description
        if same_title and same_text:
            existing['duplicate_match'] = True
            return jsonify({'notice': existing, 'duplicate_match': True, 'message': 'This notice is already saved.', 'changes': []})
    related = find_related_notice(store, title, description)
    changes = []
    if related:
        old_deadlines = deadlines_for(related)
        new_deadlines = deadlines_for({'deadline': deadline, 'analysis': analysis})
        if old_deadlines != new_deadlines and (old_deadlines or new_deadlines):
            changes.append(add_change(store, related.get('id'), related.get('title', title), 'deadline_changed', sorted(old_deadlines), sorted(new_deadlines), 'A related notice has a different deadline. Review the source notice to confirm the change.'))
        old_actions = set(normalize_text(x) for x in (related.get('analysis') or {}).get('action_items', []))
        new_actions = set(normalize_text(x) for x in analysis.get('action_items', []))
        if old_actions != new_actions and (old_actions or new_actions):
            changes.append(add_change(store, related.get('id'), related.get('title', title), 'instructions_updated', sorted(old_actions), sorted(new_actions), 'Instructions or action items differ from a previously saved related notice.'))
    created = now_iso()
    notice = {
        'id': str(uuid.uuid4()), 'title': title, 'description': description,
        'category': category, 'deadline': deadline,
        'analysis': analysis, 'created_at': created, 'updated_at': created,
        'duplicate_match': False, 'related_notice_id': related.get('id') if related else None
    }
    store['notices'].insert(0, notice)
    store['notices'] = store['notices'][:1000]
    save_store(store)
    return jsonify({'notice': notice, 'duplicate_match': False, 'changes': changes, 'message': 'Notice saved successfully.'}), 201


@app.errorhandler(413)
def file_too_large(_error):
    return jsonify({'error': 'File is too large. Maximum upload size is 10 MB.'}), 413


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5000, debug=True)
