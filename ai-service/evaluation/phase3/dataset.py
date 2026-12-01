"""Load and strictly validate the public, labeled evaluation fixture."""
import hashlib
import json
from pathlib import Path

CORPUS_PATH = Path(__file__).with_name("corpus.json")


def load_corpus(path=CORPUS_PATH):
    raw = Path(path).read_bytes()
    data = json.loads(raw)
    if not data.get("version") or not data["courses"] or not data["queries"]:
        raise ValueError("Empty or unversioned corpus")
    courses = {}
    all_chunks = set()
    for course in data["courses"]:
        course_id = course["course_id"]
        if course_id in courses or not course["chunks"]:
            raise ValueError("Duplicate or empty course")
        ids = set()
        for chunk in course["chunks"]:
            if chunk["id"] in ids or chunk["id"] in all_chunks:
                raise ValueError("Duplicate chunk ID")
            if not chunk["content"].strip() or not chunk["filename"] or chunk["page_number"] < 1:
                raise ValueError("Invalid chunk")
            ids.add(chunk["id"])
        courses[course_id] = ids
        all_chunks.update(ids)
    seen = set()
    for query in data["queries"]:
        ids = query["relevant_ids"]
        if query["id"] in seen or not query["question"].strip() or not ids or len(ids) != len(set(ids)):
            raise ValueError("Invalid or duplicate query")
        if query["course_id"] not in courses or not set(ids) <= courses[query["course_id"]]:
            raise ValueError("Relevance label outside query course")
        seen.add(query["id"])
    return data, hashlib.sha256(raw).hexdigest()
