"""
NoticeX Semantic Matching & Conflict Engine
Handles:
- Semantic similarity comparison using TF-IDF and Cosine Similarity
- Duplicate notice detection
- Cross-source deadline-change detection & existing task updates
- Conflict identification when two sources disagree
"""

import re
from typing import Dict, Any, List, Optional, Tuple
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


class NoticeMatcher:
    """
    Matches incoming notices against existing tasks to identify:
    - Exact/Near duplicates
    - Deadline extensions and task updates
    - Conflicting announcements across teachers/circulars
    """

    def __init__(self, duplicate_threshold: float = 0.82, update_threshold: float = 0.48):
        self.duplicate_threshold = duplicate_threshold
        self.update_threshold = update_threshold

    def calculate_similarity(self, text1: str, text2: str) -> float:
        """
        Computes cosine similarity between two text strings using TF-IDF.
        """
        if not text1 or not text2:
            return 0.0

        t1, t2 = text1.strip().lower(), text2.strip().lower()
        if t1 == t2:
            return 1.0

        try:
            vectorizer = TfidfVectorizer(ngram_range=(1, 2), stop_words="english")
            tfidf_matrix = vectorizer.fit_transform([t1, t2])
            sim = cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:2])[0][0]
            return float(sim)
        except Exception:
            # Fallback to Jaccard token similarity
            set1 = set(re.findall(r"\w+", t1))
            set2 = set(re.findall(r"\w+", t2))
            if not set1 or not set2:
                return 0.0
            return len(set1 & set2) / len(set1 | set2)

    def match_notice(
        self,
        extracted: Dict[str, Any],
        raw_text: str,
        sender_role: str,
        existing_tasks: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Evaluates extracted notice against all existing pending/active tasks.

        Returns decision dictionary:
        {
            "action": "create" | "update_deadline" | "duplicate" | "conflict" | "ignore",
            "matched_task": dict or None,
            "similarity_score": float,
            "change_details": dict or None,
            "conflict_details": dict or None
        }
        """
        if not extracted.get("is_actionable"):
            return {
                "action": "ignore",
                "matched_task": None,
                "similarity_score": 0.0,
                "reason": "Notice contains no actionable tasks.",
            }

        task_name = (extracted.get("task_name") or "").strip()
        new_due_date = extracted.get("due_date")
        new_location = extracted.get("location")
        is_explicit_update = extracted.get("is_update", False)
        lower_raw = raw_text.lower()

        # Find best matching existing task
        best_match = None
        best_score = 0.0

        for task in existing_tasks:
            # Score against task_name
            sim_name = self.calculate_similarity(task_name, task.get("task_name", ""))
            
            # Subject keywords bonus
            # e.g., if both mention "AI project report" or "DBMS"
            keywords = ["ai project", "dbms", "python", "os", "examination fee", "scholarship", "practical"]
            bonus = 0.0
            for kw in keywords:
                if kw in task_name.lower() and kw in task.get("task_name", "").lower():
                    bonus = 0.25
                    break
                elif kw in lower_raw and kw in task.get("task_name", "").lower():
                    bonus = 0.20
                    break

            total_score = min(1.0, sim_name + bonus)

            if total_score > best_score:
                best_score = total_score
                best_match = task

        # Decision Logic:

        # 1. No significant match -> Create new task
        if best_score < self.update_threshold or not best_match:
            return {
                "action": "create",
                "matched_task": None,
                "similarity_score": round(best_score, 2),
            }

        # We have a matched task:
        existing_due_date = best_match.get("due_date")
        existing_location = best_match.get("location")

        # 2. Check for Duplicate announcement
        dates_match = (new_due_date == existing_due_date)
        if best_score >= self.duplicate_threshold and dates_match and not is_explicit_update:
            return {
                "action": "duplicate",
                "matched_task": best_match,
                "similarity_score": round(best_score, 2),
                "reason": f"Duplicate of existing task #{best_match['id']}: '{best_match['task_name']}'.",
            }

        # 3. Check for Deadline Extension / Reschedule
        has_extension_cues = (
            is_explicit_update
            or any(w in lower_raw for w in ["extended", "postponed", "rescheduled", "new deadline", "revised", "delayed"])
        )

        if new_due_date and (new_due_date != existing_due_date):
            if has_extension_cues or sender_role in {"teacher", "admin"}:
                # Legitimate deadline change
                return {
                    "action": "update_deadline",
                    "matched_task": best_match,
                    "similarity_score": round(best_score, 2),
                    "change_details": {
                        "field": "due_date",
                        "old_value": existing_due_date,
                        "new_value": new_due_date,
                        "new_location": new_location or existing_location,
                        "reason": extracted.get("change_reason") or "Deadline updated per circular/announcement",
                    },
                }
            else:
                # Conflicting deadline without explicit extension from non-teacher role
                return {
                    "action": "conflict",
                    "matched_task": best_match,
                    "similarity_score": round(best_score, 2),
                    "conflict_details": {
                        "field": "due_date",
                        "value_a": existing_due_date,
                        "value_b": new_due_date,
                        "details": f"Notice announced deadline '{new_due_date}', conflicting with existing deadline '{existing_due_date}'.",
                    },
                }

        # 4. Location change
        if new_location and existing_location and (new_location != existing_location):
            if has_extension_cues or sender_role in {"teacher", "admin"}:
                return {
                    "action": "update_deadline",
                    "matched_task": best_match,
                    "similarity_score": round(best_score, 2),
                    "change_details": {
                        "field": "location",
                        "old_value": existing_location,
                        "new_value": new_location,
                        "reason": "Venue updated",
                    },
                }
            else:
                return {
                    "action": "conflict",
                    "matched_task": best_match,
                    "similarity_score": round(best_score, 2),
                    "conflict_details": {
                        "field": "location",
                        "value_a": existing_location,
                        "value_b": new_location,
                        "details": f"Venue conflict: '{existing_location}' vs '{new_location}'.",
                    },
                }

        # Default fallback: if similarity is moderate but no conflicts
        return {
            "action": "duplicate",
            "matched_task": best_match,
            "similarity_score": round(best_score, 2),
            "reason": f"Information matches existing task #{best_match['id']}.",
        }
