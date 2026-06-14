from __future__ import annotations

import json
from pathlib import Path
import re

from app.config import DATA_DIR, PAGES_DIR
from app.course_config import guidance_groups, load_course_config


GUIDANCE_FILE = DATA_DIR / "course_guidance.json"


def build_chapter_payload(chapters: list[str]) -> list[dict[str, object]]:
    guidance = load_chapter_guidance()
    chapter_ids = set(chapters) | set(guidance.keys())
    ordered = ["全部章节"] + sorted(
        [chapter for chapter in chapter_ids if chapter != "全部章节"],
        key=chapter_sort_key,
    )
    return [
        build_chapter_entry(chapter, guidance.get(chapter))
        for chapter in ordered
    ]


def build_chapter_entry(
    chapter: str, guidance_entry: dict[str, object] | None
) -> dict[str, object]:
    groups = normalize_groups(guidance_entry.get("groups") if guidance_entry else None)
    if not guidance_entry and chapter != "全部章节":
        groups = fallback_groups_for_chapter(chapter)
    questions = [question for group in groups for question in group["questions"]]
    return {
        "id": chapter,
        "title": guidance_entry.get("title", chapter) if guidance_entry else chapter,
        "groups": groups,
        "questions": questions,
    }


def load_chapter_guidance() -> dict[str, dict[str, object]]:
    if not GUIDANCE_FILE.exists():
        return {}
    try:
        data = json.loads(GUIDANCE_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}

    entries = data.get("chapters", [])
    if not isinstance(entries, list):
        return {}
    result: dict[str, dict[str, object]] = {}
    for entry in entries:
        if isinstance(entry, dict) and isinstance(entry.get("id"), str):
            result[entry["id"]] = entry
    return result


def normalize_groups(raw_groups: object) -> list[dict[str, object]]:
    default_groups = guidance_groups()
    if not isinstance(raw_groups, list):
        return default_groups

    by_title: dict[str, list[str]] = {}
    for group in raw_groups:
        if not isinstance(group, dict):
            continue
        title = group.get("title")
        questions = group.get("questions")
        if not isinstance(title, str) or not isinstance(questions, list):
            continue
        clean_questions = [
            question.strip()
            for question in questions
            if isinstance(question, str) and question.strip()
        ][:3]
        if clean_questions:
            by_title[title] = clean_questions

    normalized: list[dict[str, object]] = []
    for group in default_groups:
        title = str(group["title"])
        normalized.append(
            {
                "title": title,
                "questions": by_title.get(title) or template_questions(title),
            }
        )
    return normalized


def fallback_groups_for_chapter(chapter: str) -> list[dict[str, object]]:
    topic = chapter if chapter != "全部章节" else load_course_config()["course_short_name"]
    groups: list[dict[str, object]] = []
    for group in guidance_groups():
        questions = [
            str(question).replace("这一部分", topic).replace("本课程", topic)
            for question in group["questions"]
        ]
        groups.append({"title": group["title"], "questions": questions})
    return groups


def template_questions(title: str) -> list[str]:
    for group in guidance_groups():
        if group["title"] == title:
            return list(group["questions"])
    return []


def list_tools() -> list[dict[str, str]]:
    if not PAGES_DIR.exists():
        return []
    tools: list[dict[str, str]] = []
    for path in sorted(PAGES_DIR.glob("*.html")):
        tools.append(
            {
                "title": page_title(path),
                "description": "课程概念可视化交互演示",
                "url": f"/pages/{path.name}",
            }
        )
    return tools


def chapter_sort_key(chapter: str) -> tuple[int, str]:
    match = re.match(r"^(\d+)(?:\D|$)", chapter)
    if match:
        return (int(match.group(1)), chapter)
    return (9999, chapter)


def page_title(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="ignore")
    lower = text.lower()
    start = lower.find("<title>")
    end = lower.find("</title>")
    if start >= 0 and end > start:
        return text[start + len("<title>") : end].strip() or path.stem
    return path.stem
