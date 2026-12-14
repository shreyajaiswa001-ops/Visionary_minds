"""
NoticeX Structured Notice Extraction Engine
Extracts:
- Actionable tasks
- Normalized due dates & times (YYYY-MM-DD HH:MM)
- Locations / venues
- Required documents / prerequisites
- Priority classification (Urgent, Important, Normal, Non-actionable)
- Confidence scores
- Update / reschedule flags
"""

import os
import re
import json
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
import requests

# Day of week mapping
WEEKDAYS = {
    "monday": 0, "mon": 0,
    "tuesday": 1, "tue": 1, "tues": 1,
    "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thur": 3, "thurs": 3,
    "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5,
    "sunday": 6, "sun": 6,
}

MONTHS = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}


class NoticeExtractor:
    """
    Extracts structured tasks, deadlines, locations, and priorities from college notices.
    Combines LLM intelligence (when configured) with robust rule-based parsing.
    """

    def __init__(self, api_key: Optional[str] = None):
        self.gemini_api_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("NOTICE_X_AI_KEY")
        self.model_name = os.getenv("NOTICE_X_AI_MODEL", "gemini-1.5-flash")

    def extract(self, text: str, reference_time: Optional[datetime] = None) -> Dict[str, Any]:
        """
        Main extraction entry point.
        """
        if not text or not text.strip():
            return self._empty_result()

        ref_time = reference_time or datetime.now()

        # Try LLM extraction if API key is present
        if self.gemini_api_key:
            try:
                llm_result = self._extract_with_gemini(text, ref_time)
                if llm_result and llm_result.get("task_name"):
                    return llm_result
            except Exception as exc:
                print(f"[NoticeX AI] Gemini API call skipped or failed ({exc}). Using deterministic engine.")

        # Deterministic extraction fallback / default
        return self._extract_deterministic(text, ref_time)

    def _empty_result(self) -> Dict[str, Any]:
        return {
            "is_actionable": False,
            "task_name": "",
            "category": "General",
            "priority": "Non-actionable",
            "due_date": None,
            "location": None,
            "required_documents": [],
            "action_items": [],
            "confidence": 0.0,
            "summary": "No content provided.",
            "is_update": False,
            "change_reason": None,
        }

    def _extract_deterministic(self, text: str, ref_time: datetime) -> Dict[str, Any]:
        """
        High-precision rule-based parser that handles typical Indian college notices & WhatsApp circulars.
        """
        clean_text = text.strip()
        lower_text = clean_text.lower()

        # 1. Non-actionable check
        non_actionable_patterns = [
            r"^(hi|hello|hey|good morning|good evening|good afternoon|welcome|thank you|thanks|noted|ok|okay)[.!]?$",
            r"will be shared soon",
            r"have a great (weekend|day)",
            r"best of luck",
        ]
        for pat in non_actionable_patterns:
            if re.search(pat, lower_text.strip()):
                if not any(k in lower_text for k in ["submit", "submission", "deadline", "pay", "fee", "bring"]):
                    return {
                        "is_actionable": False,
                        "task_name": "",
                        "category": "General",
                        "priority": "Non-actionable",
                        "due_date": None,
                        "location": None,
                        "required_documents": [],
                        "action_items": [],
                        "confidence": 0.95,
                        "summary": clean_text[:120],
                        "is_update": False,
                        "change_reason": None,
                    }

        # 2. Update / Reschedule Detection
        is_update = False
        change_reason = None
        update_keywords = [
            r"\b(extended|postponed|rescheduled|deferred|revised)\b",
            r"\bdeadline has been extended\b",
            r"\bnew deadline\b",
            r"\bdate has been changed\b",
            r"\bupdated deadline\b",
        ]
        for pat in update_keywords:
            match = re.search(pat, lower_text)
            if match:
                is_update = True
                change_reason = f"Deadline update detected: '{match.group(0)}'"
                break

        # 3. Actionable Task Name Extraction
        task_name = self._identify_task_name(clean_text)

        # 4. Due Date & Time Extraction
        due_date = self._parse_deadline(clean_text, ref_time)

        # 5. Location / Venue Extraction
        location = self._extract_location(clean_text)

        # 6. Required Documents Extraction
        docs = self._extract_required_documents(clean_text)

        # 7. Category
        category = self._categorize(lower_text)

        # 8. Actionable status
        is_actionable = bool(task_name or due_date or docs or ("pay" in lower_text) or ("submit" in lower_text))

        # 9. Priority Classification
        priority = self._classify_priority(lower_text, due_date, ref_time, is_actionable)

        # 10. Confidence calculation
        confidence = 0.5
        if task_name:
            confidence += 0.2
        if due_date:
            confidence += 0.2
        if docs or location:
            confidence += 0.1
        confidence = min(0.98, confidence)

        if not is_actionable:
            priority = "Non-actionable"
            confidence = 0.90

        summary = self._generate_summary(task_name, due_date, location, docs)

        return {
            "is_actionable": is_actionable,
            "task_name": task_name or ("Notice Task" if is_actionable else ""),
            "category": category,
            "priority": priority,
            "due_date": due_date,
            "location": location,
            "required_documents": docs,
            "action_items": [task_name] if task_name else [],
            "confidence": round(confidence, 2),
            "summary": summary,
            "is_update": is_update,
            "change_reason": change_reason,
        }

    def _identify_task_name(self, text: str) -> str:
        """
        Extracts a clean, human-readable task title.
        """
        # Look for explicit patterns like "Submit <Subject> assignment", "Pay <Type> fee", "Bring <item>"
        patterns = [
            r"(?:please\s+)?submit\s+(?:your\s+)?([A-Za-z0-9\s&-]{3,40}?)(?:\s+by|\s+on|\s+before|\s+at|\s+in|$|\.)",
            r"(?:submission\s+of\s+)([A-Za-z0-9\s&-]{3,40}?)(?:\s+by|\s+on|\s+before|\s+at|\s+in|$|\.)",
            r"(?:pay\s+(?:your\s+)?)([A-Za-z0-9\s&-]{3,35}?)(?:\s+by|\s+on|\s+before|\s+at|\s+in|$|\.)",
            r"(?:deadline\s+for\s+)([A-Za-z0-9\s&-]{3,40}?)(?:\s+has|\s+is|\s+by|\s+on|$|\.)",
            r"(?:update:\s*(?:the\s*)?)([A-Za-z0-9\s&-]{3,40}?)(?:\s+deadline|\s+has|\s+is|$|\.)",
        ]

        # Format acronyms properly
        def format_title(s: str) -> str:
            res = s.title()
            acronyms = ["Ai", "Dbms", "Os", "Cn", "Dsa", "Daa", "Id"]
            for ac in acronyms:
                res = re.sub(rf"\b{ac}\b", ac.upper(), res)
            return res

        for pat in patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                target = m.group(1).strip()
                # Clean up target
                target = re.sub(r"\s+", " ", target)
                if len(target) > 2:
                    if "submit" in pat or "submission" in pat:
                        return f"Submit {format_title(target)}"
                    elif "pay" in pat:
                        return f"Pay {format_title(target)}"
                    else:
                        return format_title(target)

        # Subject + assignment heuristics:
        sub_match = re.search(r"\b(AI(?:\s*&\s*DS)?|DBMS|Python|CN|OS|DAA|DSA|Software Engineering|Web Development)\s+(project\s+report|assignment|practical|form|submission|exam)", text, re.IGNORECASE)
        if sub_match:
            return f"Submit {format_title(sub_match.group(0))}"

        # Examination fee / form
        if re.search(r"examination\s+fee|exam\s+form", text, re.IGNORECASE):
            return "Pay Examination Fee"

        # Scholarship
        if re.search(r"scholarship", text, re.IGNORECASE) and re.search(r"document|certificate|form|apply", text, re.IGNORECASE):
            return "Submit Scholarship Documents"

        # Events, Hackathons, Workshops, Webinars, Fests
        event_match = re.search(r"\b(Hackathon|Workshop|Seminar|Webinar|Guest Lecture|Tech Fest|Conference|Competition|Placement Drive|Campus Drive|Annual Day|Sports Meet|Cultural Fest)\b", text, re.IGNORECASE)
        if event_match:
            ev_name = event_match.group(0).title()
            # Try to grab the event prefix or topic e.g. "AI Hackathon", "Robotics Workshop"
            prefix_match = re.search(rf"\b([A-Za-z0-9\s&]{{2,25}})?\s*{re.escape(ev_name)}\b", text, re.IGNORECASE)
            full_ev = prefix_match.group(0).strip().title() if prefix_match else ev_name
            return f"Attend {full_ev}"

        # Placements and Internships
        if re.search(r"\b(interview|placement|recruitment|internship|aptitude test|job drive)\b", text, re.IGNORECASE):
            return "Placement / Internship Drive"

        return ""

    def _parse_deadline(self, text: str, ref_time: datetime) -> Optional[str]:
        """
        Parses dates and times into standard format: YYYY-MM-DD HH:MM
        """
        lower = text.lower()

        # 1. Look for explicit standard date like YYYY-MM-DD or YYYY-MM-DD HH:MM
        iso_match = re.search(r"\b(20\d{2})[-/](\d{1,2})[-/](\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?\b", text)
        if iso_match:
            y, m, d = int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3))
            hh = int(iso_match.group(4)) if iso_match.group(4) else 17
            mm = int(iso_match.group(5)) if iso_match.group(5) else 0
            return f"{y:04d}-{m:02d}-{d:02d} {hh:02d}:{mm:02d}"

        # 2. Extract time component (e.g. 3:00 PM, 5 PM, 10 AM, 17:00)
        time_match = re.search(r"\b(?:at|by)?\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", lower)
        hour = 17
        minute = 0
        if time_match:
            h = int(time_match.group(1))
            minute = int(time_match.group(2)) if time_match.group(2) else 0
            ampm = time_match.group(3)
            if ampm == "pm" and h < 12:
                hour = h + 12
            elif ampm == "am" and h == 12:
                hour = 0
            else:
                hour = h
        else:
            # 24-hour time like 17:00
            h24_match = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", text)
            if h24_match:
                hour = int(h24_match.group(1))
                minute = int(h24_match.group(2))

        # 3. Relative weekday (e.g. "on Wednesday", "by Friday", "this Wednesday", "next Monday")
        for day_name, day_idx in WEEKDAYS.items():
            if re.search(rf"\b(on|by|this|next)?\s*{day_name}\b", lower):
                current_day = ref_time.weekday()
                days_ahead = (day_idx - current_day) % 7
                if days_ahead == 0 and (ref_time.hour > hour or "next" in lower):
                    days_ahead = 7
                target_date = ref_time + timedelta(days=days_ahead)
                return f"{target_date.year:04d}-{target_date.month:02d}-{target_date.day:02d} {hour:02d}:{minute:02d}"

        # 4. "Tomorrow" or "Today"
        if "tomorrow" in lower:
            target_date = ref_time + timedelta(days=1)
            return f"{target_date.year:04d}-{target_date.month:02d}-{target_date.day:02d} {hour:02d}:{minute:02d}"
        if "today" in lower:
            return f"{ref_time.year:04d}-{ref_time.month:02d}-{ref_time.day:02d} {hour:02d}:{minute:02d}"

        # 5. Month name + Day (e.g. "30 October", "October 30", "15th Nov")
        month_day_match = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b", lower)
        if month_day_match:
            d = int(month_day_match.group(1))
            m_name = month_day_match.group(2)
            m = MONTHS.get(m_name, ref_time.month)
            year = ref_time.year
            return f"{year:04d}-{m:02d}-{d:02d} {hour:02d}:{minute:02d}"

        day_month_match = re.search(r"\b(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\s+(\d{1,2})(?:st|nd|rd|th)?\b", lower)
        if day_month_match:
            m_name = day_month_match.group(1)
            d = int(day_month_match.group(2))
            m = MONTHS.get(m_name, ref_time.month)
            year = ref_time.year
            return f"{year:04d}-{m:02d}-{d:02d} {hour:02d}:{minute:02d}"

        return None

    def _extract_location(self, text: str) -> Optional[str]:
        """
        Extracts venue or location (e.g. Auditorium, Lab 2, Room 304, Seminar Hall, Campus Ground).
        """
        match = re.search(r"\b(?:in|at|venue:?|location:?)\s*([A-Za-z0-9\s-]{2,25}?(?:Lab\s*\d+|Room\s*\d+|Auditorium|Hall\s*[A-Za-z0-9]+|Online|Google Meet|Zoom|Teams|Library|Seminar Hall|Exam Cell|Office|Ground|Campus|Conference Hall))\b", text, re.IGNORECASE)
        if match:
            return match.group(1).strip()
        # Direct pattern match for venue keywords
        direct_match = re.search(r"\b(Auditorium|Seminar Hall|Conference Room|Main Hall|Ground|Lab\s*\d+|Room\s*\d+|Exam Cell)\b", text, re.IGNORECASE)
        if direct_match:
            return direct_match.group(1).strip()
        return None

    def _extract_required_documents(self, text: str) -> List[str]:
        """
        Extracts required documents, certificates, or cards.
        """
        docs = []
        patterns = [
            (r"\b(?:college\s+)?ID\s+card\b", "College ID card"),
            (r"\bhall\s+ticket\b", "Hall Ticket"),
            (r"\bincome\s+certificate\b", "Income Certificate"),
            (r"\bcaste\s+certificate\b", "Caste Certificate"),
            (r"\bfee\s+receipt\b", "Fee Receipt"),
            (r"\bmarksheet\b", "Marksheet"),
            (r"\bbonafide\s+certificate\b", "Bonafide Certificate"),
            (r"\bpassport\s+photo(?:graph)?s?\b", "Passport Photos"),
        ]

        lower = text.lower()
        for pat, label in patterns:
            if re.search(pat, lower, re.IGNORECASE):
                docs.append(label)

        return list(dict.fromkeys(docs))  # Deduplicate

    def _categorize(self, lower: str) -> str:
        if any(w in lower for w in ["hackathon", "workshop", "seminar", "webinar", "event", "competition", "fest", "cultural", "sports"]):
            return "Events"
        if any(w in lower for w in ["placement", "interview", "internship", "job", "recruitment", "drive", "company"]):
            return "Placements"
        if any(w in lower for w in ["assignment", "project", "practical", "lab", "journal"]):
            return "Assignment"
        if any(w in lower for w in ["exam", "examination", "timetable", "test", "viva", "hall ticket"]):
            return "Exam"
        if any(w in lower for w in ["fee", "payment", "challan", "receipt", "penalty"]):
            return "Fee"
        if any(w in lower for w in ["scholarship", "freeship", "maha dbt"]):
            return "Scholarship"
        return "General"

    def _classify_priority(self, lower: str, due_date_str: Optional[str], ref_time: datetime, is_actionable: bool) -> str:
        if not is_actionable:
            return "Non-actionable"

        # Check explicit keywords
        urgent_words = ["urgent", "immediate", "immediately", "today", "final reminder", "last date", "last chance", "strict"]
        if any(w in lower for w in urgent_words):
            return "Urgent"

        # Check deadline proximity
        if due_date_str:
            try:
                deadline = datetime.strptime(due_date_str, "%Y-%m-%d %H:%M")
                delta = deadline - ref_time
                if timedelta(seconds=0) <= delta <= timedelta(hours=48):
                    return "Urgent"
            except ValueError:
                pass

        # Standard academic tasks are Important
        if any(w in lower for w in ["assignment", "report", "exam", "fee", "scholarship", "submit", "submission"]):
            return "Important"

        return "Normal"

    def _generate_summary(self, task: str, due_date: Optional[str], loc: Optional[str], docs: List[str]) -> str:
        parts = []
        if task:
            parts.append(task)
        if due_date:
            parts.append(f"Due: {due_date}")
        if loc:
            parts.append(f"Location: {loc}")
        if docs:
            parts.append(f"Required: {', '.join(docs)}")
        return " | ".join(parts) if parts else "Notice captured."

    def _extract_with_gemini(self, text: str, ref_time: datetime) -> Optional[Dict[str, Any]]:
        """
        Optional LLM extraction via Google Gemini API if API key is provided.
        """
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_name}:generateContent?key={self.gemini_api_key}"
        prompt = f"""
You are the AI notice extraction engine for NoticeX.
Reference Current Date/Time: {ref_time.strftime('%Y-%m-%d %H:%M')}

Analyze this college notice:
\"\"\"{text}\"\"\"

Output ONLY valid JSON with no markdown formatting:
{{
  "is_actionable": true/false,
  "task_name": "Short actionable task title",
  "category": "Assignment" | "Exam" | "Fee" | "Scholarship" | "General",
  "priority": "Urgent" | "Important" | "Normal" | "Non-actionable",
  "due_date": "YYYY-MM-DD HH:MM" or null,
  "location": "Venue string" or null,
  "required_documents": ["list", "of", "documents"],
  "action_items": ["step 1", "step 2"],
  "confidence": 0.0 to 1.0,
  "summary": "1-sentence synopsis",
  "is_update": true/false,
  "change_reason": "Explanation if deadline was extended or changed"
}}
"""
        resp = requests.post(
            url,
            json={"contents": [{"parts": [{"text": prompt}]}]},
            headers={"Content-Type": "application/json"},
            timeout=8,
        )
        if resp.status_code == 200:
            data = resp.json()
            raw_text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
            # Clean possible markdown block
            raw_text = re.sub(r"^```json\s*", "", raw_text)
            raw_text = re.sub(r"\s*```$", "", raw_text)
            return json.loads(raw_text)
        return None
