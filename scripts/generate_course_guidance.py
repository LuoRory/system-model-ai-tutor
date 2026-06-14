from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from app.config import DATA_DIR, KNOWLEDGE_DIR, get_settings
from app.course import chapter_sort_key, fallback_groups_for_chapter
from app.course_config import guidance_groups, load_course_config
from app.documents import DocumentUnit, load_supported_files
from app.llm_client import chat_completions_url, parse_openai_json


OUTPUT_FILE = DATA_DIR / "course_guidance.json"


async def main() -> None:
    args = parse_args()
    await generate_course_guidance(args.max_chars)


async def generate_course_guidance(max_chars: int = 90000) -> None:
    settings = get_settings()
    endpoint = settings.chat_endpoint
    units = load_supported_files(KNOWLEDGE_DIR)
    if not units:
        raise RuntimeError("No supported course files found in knowledge/.")

    prompt_text = build_material_digest(units, max_chars)
    course_config = load_course_config()
    async with httpx.AsyncClient(timeout=180) as client:
        try:
            chapters = await generate_guidance(client, endpoint, course_config, prompt_text)
        except Exception as exc:
            print(f"Warning: model generation failed, using filename fallback: {exc}")
            chapters = fallback_guidance(units)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "course_name": course_config["course_name"],
        "model": endpoint.model,
        "chapters": chapters,
    }
    OUTPUT_FILE.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Wrote {OUTPUT_FILE}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate course topic guidance from files under knowledge/."
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=90000,
        help="Maximum extracted material characters sent to the chat model.",
    )
    return parser.parse_args()


def build_material_digest(units: list[DocumentUnit], max_chars: int) -> str:
    sections: list[str] = []
    used = 0
    for unit in units:
        relative = unit.path.relative_to(KNOWLEDGE_DIR).as_posix()
        header = (
            f"文件：{relative}\n"
            f"标题：{unit.title}\n"
            f"类型：{unit.material_type}\n"
            f"位置：{unit.page_or_slide or '全文'}\n"
            f"初步主题：{unit.chapter}\n"
        )
        available = max_chars - used - len(header)
        if available <= 0:
            break
        text = unit.text[: min(len(unit.text), 1800, available)]
        sections.append(f"{header}内容摘录：\n{text}")
        used += len(header) + len(text)
    return "\n\n---\n\n".join(sections)


async def generate_guidance(
    client: httpx.AsyncClient,
    endpoint,
    course_config: dict,
    material_digest: str,
) -> list[dict[str, object]]:
    group_titles = [str(group["title"]) for group in guidance_groups()]
    system_prompt = (
        "你是课程资料结构化助手。请根据课程资料摘录归纳课程主题或章节，"
        "并为学生生成可点击的中文快捷提问。只输出 JSON，不要输出 Markdown。"
    )
    user_prompt = f"""
课程名称：{course_config["course_name"]}
学生对象：{course_config["audience"]}

请根据下方资料摘录归纳课程结构。要求：
1. 不依赖固定文件命名；如果文件名无序，请根据内容归纳主题顺序。
2. 每个主题包含 id、title、source_files、groups。
3. id 应简短稳定，优先使用“序号-主题名”；没有序号时用简短主题名。
4. groups 必须包含这些分组标题：{", ".join(group_titles)}。
5. 每个分组给 2 个适合学生点击后直接提问的问题。
6. 问题中文为主，关键术语可保留英文。

输出 JSON 格式：
{{
  "chapters": [
    {{
      "id": "1-主题名",
      "title": "1-主题名",
      "source_files": ["relative/path/to/file.pptx"],
      "groups": [
        {{"title": "{group_titles[0]}", "questions": ["问题1", "问题2"]}}
      ]
    }}
  ]
}}

资料摘录：
{material_digest}
""".strip()
    response = await client.post(
        chat_completions_url(endpoint),
        headers={
            "Authorization": f"Bearer {endpoint.api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": endpoint.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
        },
    )
    data = parse_openai_json(response, "chat/completions")
    parsed = parse_json_content(data["choices"][0]["message"]["content"].strip())
    chapters = parsed.get("chapters")
    if not isinstance(chapters, list):
        raise RuntimeError("model output does not contain chapters list")
    return validate_chapters(chapters)


def parse_json_content(content: str) -> dict:
    if content.startswith("```"):
        content = content.strip("`")
        content = content.removeprefix("json").strip()
    start = content.find("{")
    end = content.rfind("}")
    if start >= 0 and end > start:
        content = content[start : end + 1]
    return json.loads(content)


def validate_chapters(raw_chapters: list[object]) -> list[dict[str, object]]:
    chapters: list[dict[str, object]] = []
    for entry in raw_chapters:
        if not isinstance(entry, dict):
            continue
        chapter_id = clean_string(entry.get("id"))
        title = clean_string(entry.get("title")) or chapter_id
        if not chapter_id:
            continue
        source_files = [
            item.strip()
            for item in entry.get("source_files", [])
            if isinstance(item, str) and item.strip()
        ]
        chapters.append(
            {
                "id": chapter_id,
                "title": title,
                "source_files": source_files,
                "groups": validate_groups(entry.get("groups"), chapter_id),
            }
        )
    chapters.sort(key=lambda item: chapter_sort_key(str(item["id"])))
    return chapters


def validate_groups(raw_groups: object, chapter_id: str) -> list[dict[str, object]]:
    defaults = fallback_groups_for_chapter(chapter_id)
    titles = [str(group["title"]) for group in defaults]
    if not isinstance(raw_groups, list):
        return defaults

    by_title: dict[str, list[str]] = {}
    for group in raw_groups:
        if not isinstance(group, dict):
            continue
        title = clean_string(group.get("title"))
        questions = group.get("questions")
        if title not in titles or not isinstance(questions, list):
            continue
        clean_questions = [
            question.strip()
            for question in questions
            if isinstance(question, str) and question.strip()
        ][:2]
        if clean_questions:
            by_title[title] = clean_questions

    return [
        {
            "title": group["title"],
            "questions": by_title.get(str(group["title"])) or group["questions"],
        }
        for group in defaults
    ]


def fallback_guidance(units: list[DocumentUnit]) -> list[dict[str, object]]:
    by_chapter: dict[str, set[str]] = {}
    for unit in units:
        relative = unit.path.relative_to(KNOWLEDGE_DIR).as_posix()
        by_chapter.setdefault(unit.chapter, set()).add(relative)
    return [
        {
            "id": chapter,
            "title": chapter,
            "source_files": sorted(files),
            "groups": fallback_groups_for_chapter(chapter),
        }
        for chapter, files in sorted(by_chapter.items(), key=lambda item: chapter_sort_key(item[0]))
    ]


def clean_string(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


if __name__ == "__main__":
    asyncio.run(main())
