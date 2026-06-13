from __future__ import annotations

import json
from pathlib import Path
import re

from app.config import DATA_DIR, PAGES_DIR


GUIDANCE_FILE = DATA_DIR / "chapter_guidance.json"
GROUP_TITLES = ["概念理解", "方法与公式", "例题练习", "复习自测"]
DEFAULT_GROUPS = [
    {
        "title": "概念理解",
        "questions": [
            "这一章的核心概念是什么？请用适合初学者的方式解释。",
            "这一章有哪些容易混淆的概念？请对比说明。",
        ],
    },
    {
        "title": "方法与公式",
        "questions": [
            "请根据课程 PPT 梳理这一章的公式或推导思路。",
            "这一章有哪些常见模型假设？这些假设分别意味着什么？",
        ],
    },
    {
        "title": "例题练习",
        "questions": [
            "请给我一个适合复习这一章的例题思路。",
            "如果遇到这一章的计算题，通常应该按什么步骤分析？",
        ],
    },
    {
        "title": "复习自测",
        "questions": [
            "请用几个问题帮我检查是否理解了这一章。",
            "复习这一章时，最应该回到 PPT 哪些内容核对？",
        ],
    },
]


def build_chapter_payload(chapters: list[str]) -> list[dict[str, object]]:
    guidance = load_chapter_guidance()
    ordered = ["全部章节"] + sorted(
        [chapter for chapter in chapters if chapter != "全部章节"],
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
    if not isinstance(raw_groups, list):
        return DEFAULT_GROUPS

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
    for title in GROUP_TITLES:
        normalized.append(
            {
                "title": title,
                "questions": by_title.get(title) or template_questions(title),
            }
        )
    return normalized


def fallback_groups_for_chapter(chapter: str) -> list[dict[str, object]]:
    topic = chapter if chapter != "全部章节" else "本课程"
    return [
        {
            "title": "概念理解",
            "questions": [
                f"{topic} 的核心概念是什么？请结合课程 PPT 解释。",
                f"{topic} 中有哪些容易混淆的术语或概念？",
            ],
        },
        {
            "title": "方法与公式",
            "questions": [
                f"请梳理 {topic} 涉及的主要公式和使用条件。",
                f"学习 {topic} 时需要注意哪些模型假设？",
            ],
        },
        {
            "title": "例题练习",
            "questions": [
                f"请给我一个 {topic} 相关例题的解题思路。",
                f"遇到 {topic} 的计算题时，第一步应该判断什么？",
            ],
        },
        {
            "title": "复习自测",
            "questions": [
                f"请用几个问题检查我是否掌握了 {topic}。",
                f"复习 {topic} 时应该优先查看哪些 PPT 内容？",
            ],
        },
    ]


def template_questions(title: str) -> list[str]:
    for group in DEFAULT_GROUPS:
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
