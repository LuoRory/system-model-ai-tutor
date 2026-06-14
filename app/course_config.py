from __future__ import annotations

import copy
import json
from functools import lru_cache
from typing import Any

from app.config import DATA_DIR


COURSE_CONFIG_FILE = DATA_DIR / "course_config.json"
COURSE_CONFIG_EXAMPLE_FILE = DATA_DIR / "course_config.example.json"

DEFAULT_COURSE_CONFIG: dict[str, Any] = {
    "course_name": "默认课程",
    "course_short_name": "默认课程",
    "audience": "正在学习本课程的学生",
    "assistant_name": "课程 AI 助教",
    "ui": {
        "brand": "课程 AI 助教",
        "page_title": "课程 AI 助教",
        "chat_title": "课程答疑",
        "chat_subtitle": "适合询问概念、模型假设、公式含义、例题思路和课程资料内容。",
        "material_scope_title": "资料范围",
        "material_scope": "优先基于课程 PPT、教材和课程大纲回答，并显示可核对的来源位置。",
        "tools_title": "概念可视化",
        "tools_subtitle": "打开课程关键概念的交互演示页面，配合资料和问答理解概念含义。",
        "empty_chat": "选择章节或直接输入问题，开始课程答疑。",
        "empty_tools": "暂无可视化工具。把 HTML 文件放入 static/pages/ 后会自动显示。",
        "source_title": "课程资料来源",
    },
    "answer_preferences": {
        "structure": ["结论", "解释", "资料对应", "巩固例题"],
        "include_exercise": True,
        "allow_limited_extension": True,
        "language": "中文",
    },
    "default_guidance_groups": [
        {
            "title": "概念理解",
            "questions": [
                "这一部分的核心概念是什么？请用适合初学者的方式解释。",
                "这一部分有哪些容易混淆的概念？请对比说明。",
            ],
        },
        {
            "title": "方法与公式",
            "questions": [
                "请根据课程资料梳理这一部分的公式或推导思路。",
                "这一部分有哪些常见模型假设？这些假设分别意味着什么？",
            ],
        },
        {
            "title": "例题练习",
            "questions": [
                "请给我一个适合复习这一部分的例题思路。",
                "如果遇到这一部分的计算题，通常应该按什么步骤分析？",
            ],
        },
        {
            "title": "复习自测",
            "questions": [
                "请用几个问题帮我检查是否理解了这一部分。",
                "复习这一部分时，最应该回到哪些课程资料核对？",
            ],
        },
    ],
    "model_options": {
        "chat": [],
        "vision": [],
    },
}


@lru_cache
def load_course_config() -> dict[str, Any]:
    config = copy.deepcopy(DEFAULT_COURSE_CONFIG)
    path = COURSE_CONFIG_FILE if COURSE_CONFIG_FILE.exists() else COURSE_CONFIG_EXAMPLE_FILE
    if path.exists():
        try:
            user_config = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"课程配置文件不是有效 JSON：{path}") from exc
        if not isinstance(user_config, dict):
            raise RuntimeError(f"课程配置文件根节点必须是对象：{path}")
        config = deep_merge(config, user_config)
    return config


def clear_course_config_cache() -> None:
    load_course_config.cache_clear()


def public_course_config() -> dict[str, Any]:
    config = load_course_config()
    course_name = normalized_course_name(config)
    ui = copy.deepcopy(config["ui"])
    brand = f"{course_name} AI 助教" if course_name else "课程 AI 助教"
    ui["brand"] = brand
    ui["page_title"] = brand
    ui["chat_title"] = "课程答疑"
    ui["chat_subtitle"] = "适合询问概念、模型假设、公式含义、例题思路和课程资料内容。"
    ui["material_scope_title"] = "资料范围"
    ui["material_scope"] = "优先基于课程资料回答，并显示可核对的来源位置。"
    return {
        "course_name": course_name,
        "course_short_name": course_name or config["course_short_name"],
        "audience": "正在学习本课程的学生",
        "assistant_name": "课程 AI 助教",
        "ui": ui,
    }


def normalized_course_name(config: dict[str, Any] | None = None) -> str:
    config = config or load_course_config()
    value = config.get("course_name")
    if not isinstance(value, str):
        return "默认课程"
    value = value.strip()
    return "默认课程" if not value or value == "你的课程名称" else value


def guidance_groups() -> list[dict[str, object]]:
    groups = load_course_config().get("default_guidance_groups")
    if not isinstance(groups, list):
        groups = DEFAULT_COURSE_CONFIG["default_guidance_groups"]
    normalized: list[dict[str, object]] = []
    for group in groups:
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
            normalized.append({"title": title, "questions": clean_questions})
    return normalized or copy.deepcopy(DEFAULT_COURSE_CONFIG["default_guidance_groups"])


def model_options(kind: str, fallback_model: str) -> list[dict[str, str]]:
    configured = load_course_config().get("model_options", {}).get(kind, [])
    options: list[dict[str, str]] = []
    if isinstance(configured, list):
        for item in configured:
            if not isinstance(item, dict):
                continue
            value = item.get("value")
            if not isinstance(value, str) or not value.strip():
                continue
            options.append(
                {
                    "value": value.strip(),
                    "label": str(item.get("label") or value).strip(),
                    "mode": str(item.get("mode") or "").strip(),
                    "description": str(item.get("description") or "").strip(),
                }
            )
    if not options and fallback_model:
        options.append(
            {
                "value": fallback_model,
                "label": fallback_model,
                "mode": "服务器默认",
                "description": "由 .env 配置",
            }
        )
    return options


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged
