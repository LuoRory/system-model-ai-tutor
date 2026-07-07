from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import httpx
from fastapi import HTTPException, Request, UploadFile

from app.config import (
    DATA_DIR,
    ENV_FILE,
    KNOWLEDGE_DIR,
    STORAGE_DIR,
    ModelEndpoint,
    Settings,
    clear_settings_cache,
    get_settings,
    get_settings_unchecked,
    missing_required_settings,
)
from app.course_config import (
    COURSE_CONFIG_FILE,
    clear_course_config_cache,
    load_course_config,
    normalized_course_name,
)
from app.documents import SUPPORTED_EXTENSIONS, build_chunks, load_supported_files
from app.llm_client import OpenAICompatibleClient, chat_completions_url, parse_openai_json
from app.rag import RAGService
from scripts.generate_course_guidance import generate_course_guidance


MATERIAL_EXTENSIONS = SUPPORTED_EXTENSIONS


@dataclass
class BuildState:
    running: bool = False
    stage: str = "idle"
    ok: bool = False
    started_at: float | None = None
    finished_at: float | None = None
    documents: int = 0
    chunks: int = 0
    logs: list[str] = field(default_factory=list)
    error: str = ""

    def snapshot(self) -> dict[str, object]:
        elapsed = 0.0
        end = self.finished_at or time.time()
        if self.started_at:
            elapsed = round(end - self.started_at, 1)
        return {
            "running": self.running,
            "stage": self.stage,
            "ok": self.ok,
            "elapsed_seconds": elapsed,
            "documents": self.documents,
            "chunks": self.chunks,
            "logs": self.logs[-80:],
            "error": self.error,
        }


build_state = BuildState()
build_lock = asyncio.Lock()


def require_local_request(request: Request) -> None:
    host = request.client.host if request.client else ""
    if host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
        raise HTTPException(status_code=403, detail="Setup 管理接口仅允许本机访问。")


def setup_status() -> dict[str, object]:
    settings = get_settings_unchecked()
    required_missing = missing_required_settings(settings)
    vision_missing = missing_required_settings(settings, include_vision=True)
    materials = material_summary()
    index_path = STORAGE_DIR / "index.json"
    guidance_path = DATA_DIR / "course_guidance.json"
    course_config_exists = COURSE_CONFIG_FILE.exists()
    course_name = normalized_course_name()
    index_stale = is_index_stale(index_path)
    ready = (
        not required_missing
        and materials["total"] > 0
        and index_path.exists()
        and not index_stale
    )
    needs_build = materials["total"] > 0 and (not index_path.exists() or index_stale)
    return {
        "ready": ready,
        "needs_setup": not ready,
        "needs_build": needs_build,
        "course_name": course_name,
        "config": {
            "env_exists": ENV_FILE.exists(),
            "course_config_exists": course_config_exists,
            "course_name_configured": True,
            "missing": required_missing,
            "vision_configured": not any(item.startswith("VISION_") for item in vision_missing),
        },
        "materials": materials,
        "index": {
            "exists": index_path.exists(),
            "stale": index_stale,
            "path": str(index_path),
        },
        "guidance": {
            "exists": guidance_path.exists(),
            "path": str(guidance_path),
        },
        "local_urls": ["http://127.0.0.1:8000", "http://localhost:8000"],
        "build": build_state.snapshot(),
    }


def current_model_config() -> dict[str, object]:
    settings = get_settings_unchecked()
    return {
        "embedding": endpoint_payload(settings.embedding_endpoint),
        "chat": endpoint_payload(settings.chat_endpoint),
        "vision": endpoint_payload(settings.vision_endpoint),
    }


def endpoint_payload(endpoint: ModelEndpoint) -> dict[str, str]:
    return {
        "base_url": endpoint.base_url,
        "model": endpoint.model,
        "api_key": endpoint.api_key,
    }


def material_summary() -> dict[str, object]:
    counts: dict[str, int] = {}
    files: list[dict[str, str]] = []
    if KNOWLEDGE_DIR.exists():
        for path in sorted(KNOWLEDGE_DIR.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in MATERIAL_EXTENSIONS:
                continue
            kind = "slides" if path.suffix.lower() == ".pptx" else "reference"
            counts[kind] = counts.get(kind, 0) + 1
            files.append(
                {
                    "name": path.name,
                    "type": kind,
                    "path": path.relative_to(KNOWLEDGE_DIR).as_posix(),
                }
            )
    return {"total": len(files), "counts": counts, "files": files}


def is_index_stale(index_path: Path) -> bool:
    if not index_path.exists() or not KNOWLEDGE_DIR.exists():
        return False
    index_mtime = index_path.stat().st_mtime
    for path in KNOWLEDGE_DIR.rglob("*"):
        if path.is_file() and path.suffix.lower() in MATERIAL_EXTENSIONS:
            if path.stat().st_mtime > index_mtime:
                return True
    return False


def write_model_config(payload: dict[str, object]) -> dict[str, object]:
    values = {
        "EMBEDDING_API_KEY": str(payload.get("embedding_api_key") or "").strip(),
        "EMBEDDING_BASE_URL": str(payload.get("embedding_base_url") or "").strip(),
        "EMBEDDING_MODEL": str(payload.get("embedding_model") or "").strip(),
        "CHAT_API_KEY": str(payload.get("chat_api_key") or "").strip(),
        "CHAT_BASE_URL": str(payload.get("chat_base_url") or "").strip(),
        "CHAT_MODEL": str(payload.get("chat_model") or "").strip(),
        "VISION_API_KEY": str(payload.get("vision_api_key") or "").strip(),
        "VISION_BASE_URL": str(payload.get("vision_base_url") or "").strip(),
        "VISION_MODEL": str(payload.get("vision_model") or "").strip(),
    }
    missing = [
        key
        for key in (
            "EMBEDDING_API_KEY",
            "EMBEDDING_BASE_URL",
            "EMBEDDING_MODEL",
            "CHAT_API_KEY",
            "CHAT_BASE_URL",
            "CHAT_MODEL",
        )
        if not values[key]
    ]
    if missing:
        raise HTTPException(status_code=400, detail=f"必填模型配置缺失：{', '.join(missing)}")
    ENV_FILE.write_text(env_text(values), encoding="utf-8")
    clear_settings_cache()
    return {"ok": True, "missing": missing_required_settings(get_settings_unchecked())}


def env_text(values: dict[str, str]) -> str:
    lines = [
        "# Generated by local setup wizard.",
        f"EMBEDDING_API_KEY={values['EMBEDDING_API_KEY']}",
        f"EMBEDDING_BASE_URL={values['EMBEDDING_BASE_URL']}",
        f"EMBEDDING_MODEL={values['EMBEDDING_MODEL']}",
        "",
        f"CHAT_API_KEY={values['CHAT_API_KEY']}",
        f"CHAT_BASE_URL={values['CHAT_BASE_URL']}",
        f"CHAT_MODEL={values['CHAT_MODEL']}",
        "",
        f"VISION_API_KEY={values['VISION_API_KEY']}",
        f"VISION_BASE_URL={values['VISION_BASE_URL']}",
        f"VISION_MODEL={values['VISION_MODEL']}",
        "",
    ]
    return "\n".join(lines)


def write_course_config(payload: dict[str, object]) -> dict[str, object]:
    config = load_course_config()
    course_name = str(payload.get("course_name") or "").strip() or "默认课程"
    config["course_name"] = course_name
    config["course_short_name"] = course_name
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    COURSE_CONFIG_FILE.write_text(
        json.dumps({"course_name": course_name}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    clear_course_config_cache()
    return {"ok": True, "course_config": load_course_config()}


async def save_materials(files: list[UploadFile]) -> dict[str, object]:
    if not files:
        raise HTTPException(status_code=400, detail="请至少上传一个课程资料文件。")
    saved: list[dict[str, str]] = []
    for file in files:
        original = Path(file.filename or "").name
        suffix = Path(original).suffix.lower()
        if suffix not in MATERIAL_EXTENSIONS:
            raise HTTPException(status_code=400, detail=f"不支持的文件类型：{original}")
        target_dir = KNOWLEDGE_DIR / ("slides" if suffix == ".pptx" else "reference")
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / original
        content = await file.read()
        target.write_bytes(content)
        saved.append(
            {
                "name": original,
                "type": "slides" if suffix == ".pptx" else "reference",
                "path": target.relative_to(KNOWLEDGE_DIR).as_posix(),
            }
        )
    return {"ok": True, "saved": saved, "materials": material_summary()}


def endpoint_from_payload(payload: dict[str, object] | None) -> ModelEndpoint | None:
    if not isinstance(payload, dict):
        return None
    base_url = str(payload.get("base_url") or "").strip()
    model = str(payload.get("model") or "").strip()
    api_key = str(payload.get("api_key") or "").strip()
    if not base_url and not model and not api_key:
        return None
    missing = []
    if not base_url:
        missing.append("Base URL")
    if not model:
        missing.append("Model")
    if not api_key:
        missing.append("API Key")
    if missing:
        raise RuntimeError(f"当前表单配置缺失：{', '.join(missing)}。")
    return ModelEndpoint(base_url=base_url, api_key=api_key, model=model)


async def test_model(
    kind: Literal["embedding", "chat", "vision"],
    endpoint_override: ModelEndpoint | None = None,
) -> dict[str, object]:
    settings = get_settings_unchecked()
    if kind == "embedding":
        endpoint = endpoint_override or settings.embedding_endpoint
        client = OpenAICompatibleClient(settings, endpoint)
        embeddings = await client.embed(["本地部署配置测试"])
        return {"ok": True, "message": f"Embedding 测试成功，维度 {len(embeddings[0])}。"}
    if kind == "chat":
        endpoint = endpoint_override or settings.chat_endpoint
        answer = await test_chat_completion(settings, endpoint, "请回复：测试成功。")
        return {"ok": True, "message": f"Chat 测试成功：{answer[:80]}"}

    endpoint = endpoint_override or settings.vision_endpoint
    if not endpoint.base_url.strip() or not endpoint.api_key.strip() or not endpoint.model.strip():
        return {"ok": False, "message": "Vision 未配置，图片功能可暂时跳过。"}
    answer = await test_chat_completion(settings, endpoint, "请回复：图片模型文本通道测试成功。")
    return {"ok": True, "message": f"Vision 测试成功：{answer[:80]}"}


async def list_remote_models(payload: dict[str, object]) -> dict[str, object]:
    base_url = str(payload.get("base_url") or "").strip()
    api_key = str(payload.get("api_key") or "").strip()
    if not base_url or not api_key:
        raise HTTPException(status_code=400, detail="请先填写 Base URL 和 API Key。")

    url = models_url(base_url)
    async with httpx.AsyncClient(timeout=45) as client:
        response = await client.get(
            url,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )
    data = parse_openai_json(response, "models")
    models = extract_model_ids(data)
    if not models:
        raise HTTPException(status_code=502, detail="模型列表为空或返回格式不支持。")
    return {"ok": True, "models": models, "url": url}


def models_url(base_url: str) -> str:
    normalized = base_url.rstrip("/")
    for suffix in ("/chat/completions", "/embeddings"):
        if normalized.endswith(suffix):
            normalized = normalized[: -len(suffix)]
            break
    return f"{normalized}/models"


def extract_model_ids(data: object) -> list[str]:
    candidates: object = []
    if isinstance(data, dict):
        candidates = data.get("data") or data.get("models") or []
    elif isinstance(data, list):
        candidates = data

    model_ids: list[str] = []
    if isinstance(candidates, list):
        for item in candidates:
            if isinstance(item, str):
                model_ids.append(item)
            elif isinstance(item, dict):
                value = item.get("id") or item.get("name") or item.get("model")
                if isinstance(value, str):
                    model_ids.append(value)
    return sorted(set(model_ids), key=str.lower)


async def test_chat_completion(settings: Settings, endpoint: ModelEndpoint, prompt: str) -> str:
    if not endpoint.has_api_key:
        raise RuntimeError("API key is not configured.")
    async with httpx.AsyncClient(timeout=45) as client:
        response = await client.post(
            chat_completions_url(endpoint),
            headers={
                "Authorization": f"Bearer {endpoint.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": endpoint.model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0,
            },
        )
    data = parse_openai_json(response, "chat/completions")
    return data["choices"][0]["message"]["content"].strip()


async def start_build_task(rag_service: RAGService) -> dict[str, object]:
    if build_lock.locked() or build_state.running:
        raise HTTPException(status_code=409, detail="构建任务正在运行。")
    build_state.running = True
    build_state.stage = "queued"
    build_state.ok = False
    build_state.error = ""
    build_state.logs = ["构建任务已加入队列。"]
    build_state.started_at = time.time()
    build_state.finished_at = None
    asyncio.create_task(run_build(rag_service))
    return {"ok": True, "build": build_state.snapshot()}


async def run_build(rag_service: RAGService) -> None:
    async with build_lock:
        reset_build_state()
        try:
            log("开始生成 RAG 索引。")
            build_state.stage = "indexing"
            stats = await rag_service.rebuild_index()
            build_state.documents = stats["documents"]
            build_state.chunks = stats["chunks"]
            log(f"索引完成：{stats['documents']} 个文件，{stats['chunks']} 个片段。")

            build_state.stage = "guidance"
            log("开始生成课程引导。")
            try:
                await generate_course_guidance()
                log("课程引导生成完成。")
            except Exception as exc:
                log(f"课程引导生成失败，将使用默认快捷问题：{exc}")

            rag_service.store.load()
            build_state.stage = "done"
            build_state.ok = True
            log("构建流程完成，可以进入课程问答。")
        except Exception as exc:
            build_state.stage = "failed"
            build_state.error = str(exc)
            log(f"构建失败：{exc}")
        finally:
            build_state.running = False
            build_state.finished_at = time.time()


def reset_build_state() -> None:
    build_state.running = True
    build_state.stage = "starting"
    build_state.ok = False
    build_state.started_at = time.time()
    build_state.finished_at = None
    build_state.documents = 0
    build_state.chunks = 0
    build_state.logs = []
    build_state.error = ""


def log(message: str) -> None:
    build_state.logs.append(message)
