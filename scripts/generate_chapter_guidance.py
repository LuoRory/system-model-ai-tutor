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
from app.course import GROUP_TITLES, chapter_sort_key, fallback_groups_for_chapter
from app.documents import infer_chapter, load_pptx_units
from app.llm_client import chat_completions_url, parse_openai_json


OUTPUT_FILE = DATA_DIR / "chapter_guidance.json"


async def main() -> None:
    args = parse_args()
    settings = get_settings()
    chat_endpoint = settings.chat_endpoint
    if not chat_endpoint.has_api_key:
        raise RuntimeError("CHAT_API_KEY is not configured in .env.")

    slide_paths = sorted(
        (KNOWLEDGE_DIR / "slides").glob("ME2232-Lecture-*.pptx"),
        key=lambda path: chapter_sort_key(infer_chapter(path)),
    )
    if args.limit:
        slide_paths = slide_paths[: args.limit]
    if not slide_paths:
        raise RuntimeError("No ME2232-Lecture-*.pptx files found in knowledge/slides.")

    chapters = []
    async with httpx.AsyncClient(timeout=180) as client:
        for path in slide_paths:
            chapter_id = infer_chapter(path)
            print(f"Generating guidance for {chapter_id} ...")
            ppt_text = extract_ppt_text(path, args.max_chars)
            try:
                groups = await generate_groups(
                    client, chat_endpoint, chapter_id, path.stem, ppt_text
                )
            except Exception as exc:
                print(f"  Warning: generation failed for {chapter_id}: {exc}")
                groups = fallback_groups_for_chapter(chapter_id)
            chapters.append(
                {
                    "id": chapter_id,
                    "title": chapter_id,
                    "source": path.relative_to(ROOT_DIR).as_posix(),
                    "groups": groups,
                }
            )

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": chat_endpoint.model,
        "chapters": chapters,
    }
    OUTPUT_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {OUTPUT_FILE}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate chapter guidance questions.")
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Only generate the first N lectures, useful for testing.",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=60000,
        help="Maximum extracted PPT characters sent per lecture.",
    )
    return parser.parse_args()


def extract_ppt_text(path: Path, max_chars: int) -> str:
    units = load_pptx_units(path, "slides", infer_chapter(path))
    sections = [f"{unit.page_or_slide}\n{unit.text}" for unit in units]
    text = "\n\n".join(sections)
    if max_chars > 0 and len(text) > max_chars:
        return text[:max_chars]
    return text


async def generate_groups(
    client: httpx.AsyncClient,
    chat_endpoint,
    chapter_id: str,
    lecture_title: str,
    ppt_text: str,
) -> list[dict[str, object]]:
    system_prompt = (
        "你是《系统模型》本科课程的教学助教。"
        "你的任务是根据一章 PPT 内容，为学生生成中文快捷提问。"
        "问题要适合学生点击后直接向 AI 助教提问，关键英文术语保留英文。"
        "只输出 JSON，不要输出 Markdown。"
    )
    user_prompt = f"""
章节：{chapter_id}
文件名：{lecture_title}

请基于下面 PPT 文本生成 4 组快捷提问，每组 2 个问题。
分组标题必须严格是：{", ".join(GROUP_TITLES)}

输出 JSON 格式：
{{
  "groups": [
    {{"title": "概念理解", "questions": ["问题1", "问题2"]}},
    {{"title": "方法与公式", "questions": ["问题1", "问题2"]}},
    {{"title": "例题练习", "questions": ["问题1", "问题2"]}},
    {{"title": "复习自测", "questions": ["问题1", "问题2"]}}
  ]
}}

PPT 文本：
{ppt_text}
""".strip()
    response = await client.post(
        chat_completions_url(chat_endpoint),
        headers={
            "Authorization": f"Bearer {chat_endpoint.api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": chat_endpoint.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
        },
    )
    data = parse_openai_json(response, "chat/completions")
    content = data["choices"][0]["message"]["content"].strip()
    parsed = parse_json_content(content)
    return validate_groups(parsed.get("groups"), chapter_id)


def parse_json_content(content: str) -> dict:
    if content.startswith("```"):
        content = content.strip("`")
        content = content.removeprefix("json").strip()
    start = content.find("{")
    end = content.rfind("}")
    if start >= 0 and end > start:
        content = content[start : end + 1]
    return json.loads(content)


def validate_groups(raw_groups: object, chapter_id: str) -> list[dict[str, object]]:
    if not isinstance(raw_groups, list):
        return fallback_groups_for_chapter(chapter_id)

    by_title: dict[str, list[str]] = {}
    for group in raw_groups:
        if not isinstance(group, dict):
            continue
        title = group.get("title")
        questions = group.get("questions")
        if title not in GROUP_TITLES or not isinstance(questions, list):
            continue
        clean_questions = [
            question.strip()
            for question in questions
            if isinstance(question, str) and question.strip()
        ][:2]
        if len(clean_questions) == 2:
            by_title[title] = clean_questions

    fallback = {group["title"]: group["questions"] for group in fallback_groups_for_chapter(chapter_id)}
    return [
        {
            "title": title,
            "questions": by_title.get(title) or fallback[title],
        }
        for title in GROUP_TITLES
    ]


if __name__ == "__main__":
    asyncio.run(main())
