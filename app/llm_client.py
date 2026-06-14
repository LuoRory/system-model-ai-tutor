from __future__ import annotations

import json

import httpx

from app.course_config import load_course_config
from app.config import ModelEndpoint, Settings
from app.prompts import (
    VISION_TRANSCRIPTION_SYSTEM_PROMPT,
    build_course_assistant_system_prompt,
    build_text_user_prompt,
    build_vision_user_text,
)


class OpenAICompatibleClient:
    def __init__(self, settings: Settings, endpoint: ModelEndpoint | None = None) -> None:
        self.endpoint = endpoint or settings.chat_endpoint
        if not self.endpoint.has_api_key:
            raise RuntimeError("API key is not configured.")
        self.settings = settings
        self.headers = {
            "Authorization": f"Bearer {self.endpoint.api_key}",
            "Content-Type": "application/json",
        }

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        payload = {
            "model": self.endpoint.model,
            "input": texts,
        }
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.post(
                f"{self.endpoint.normalized_base_url}/embeddings",
                headers=self.headers,
                json=payload,
            )
        data = parse_openai_json(response, "embeddings")
        embeddings = data["data"]
        return [
            item["embedding"]
            for item in sorted(embeddings, key=lambda item: item["index"])
        ]

    async def chat(
        self,
        question: str,
        context: str,
        chapter: str | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> str:
        history_text = format_history(history or [])
        user_prompt = build_text_user_prompt(
            question=question,
            context=context,
            chapter=chapter,
            history_text=history_text,
        )
        payload = {
            "model": self.endpoint.model,
            "messages": [
                {
                    "role": "system",
                    "content": build_course_assistant_system_prompt(load_course_config()),
                },
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
        }
        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(
                chat_completions_url(self.endpoint),
                headers=self.headers,
                json=payload,
            )
        data = parse_openai_json(response, "chat/completions")
        return data["choices"][0]["message"]["content"].strip()

    async def describe_images(self, question: str, images: list[str]) -> str:
        payload = {
            "model": self.endpoint.model,
            "messages": [
                {
                    "role": "system",
                    "content": VISION_TRANSCRIPTION_SYSTEM_PROMPT,
                },
                {
                    "role": "user",
                    "content": build_multimodal_content(
                        question or "请转写并描述图片中的题目内容。", images
                    ),
                },
            ],
            "temperature": 0.1,
        }
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                chat_completions_url(self.endpoint),
                headers=self.headers,
                json=payload,
            )
        data = parse_openai_json(response, "chat/completions")
        return data["choices"][0]["message"]["content"].strip()

    async def vision_answer(
        self,
        question: str,
        image_summary: str,
        images: list[str],
        context: str,
        chapter: str | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> str:
        text = build_vision_user_text(
            question=question,
            image_summary=image_summary,
            context=context,
            chapter=chapter,
            history_text=format_history(history or []),
        )
        payload = {
            "model": self.endpoint.model,
            "messages": [
                {
                    "role": "system",
                    "content": build_course_assistant_system_prompt(load_course_config()),
                },
                {"role": "user", "content": build_multimodal_content(text, images)},
            ],
            "temperature": 0.2,
        }
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                chat_completions_url(self.endpoint),
                headers=self.headers,
                json=payload,
            )
        data = parse_openai_json(response, "chat/completions")
        return data["choices"][0]["message"]["content"].strip()


def chat_completions_url(endpoint: ModelEndpoint) -> str:
    base_url = endpoint.normalized_base_url
    if base_url.endswith("/chat/completions"):
        return base_url
    return f"{base_url}/chat/completions"


def build_multimodal_content(text: str, images: list[str]) -> list[dict[str, object]]:
    content: list[dict[str, object]] = [{"type": "text", "text": text}]
    for image in images:
        content.append({"type": "image_url", "image_url": {"url": image}})
    return content


def parse_openai_json(response: httpx.Response, endpoint: str) -> dict:
    body_preview = response.text[:500].replace("\n", " ").strip()
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise RuntimeError(
            f"{endpoint} 接口返回 HTTP {response.status_code}：{body_preview}"
        ) from exc

    try:
        data = response.json()
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"{endpoint} 接口没有返回 JSON。请检查对应 BASE_URL 是否正确。"
            f"返回内容片段：{body_preview}"
        ) from exc

    if endpoint == "embeddings" and "data" not in data:
        raise RuntimeError(f"embeddings 返回缺少 data 字段：{body_preview}")
    if endpoint == "chat/completions" and "choices" not in data:
        raise RuntimeError(f"chat/completions 返回缺少 choices 字段：{body_preview}")
    if endpoint == "models" and not any(key in data for key in ("data", "models")):
        raise RuntimeError(f"models 返回缺少 data/models 字段：{body_preview}")
    return data


def format_history(history: list[dict[str, str]], limit: int = 6) -> str:
    if not history:
        return "无"
    lines: list[str] = []
    for item in history[-limit:]:
        role = "学生" if item.get("role") == "user" else "助教"
        content = (item.get("content") or "").strip()
        if content:
            lines.append(f"{role}：{content[:800]}")
    return "\n".join(lines) if lines else "无"
