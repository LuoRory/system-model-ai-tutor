from __future__ import annotations

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import ModelEndpoint, PAGES_DIR, STATIC_DIR, get_settings
from app.course import build_chapter_payload, list_tools
from app.course_config import model_options as configured_model_options
from app.course_config import public_course_config
from app.rag import RAGService
from app.setup import (
    require_local_request,
    save_materials,
    setup_status,
    start_build_task,
    test_model,
    list_remote_models,
    write_course_config,
    write_model_config,
    current_model_config,
    build_state,
)


app = FastAPI(title="Course AI Tutor")
rag_service = RAGService()

MAX_IMAGES = 3
MAX_IMAGE_BYTES = 5 * 1024 * 1024
ALLOWED_IMAGE_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}


class ClientEndpointConfig(BaseModel):
    api_key: str | None = None
    model: str | None = None


class ClientConfig(BaseModel):
    chat: ClientEndpointConfig | None = None
    vision: ClientEndpointConfig | None = None


class ChatRequest(BaseModel):
    question: str
    chapter: str | None = None
    history: list[dict[str, str]] = Field(default_factory=list)
    images: list[str] = Field(default_factory=list)
    client_config: ClientConfig | None = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[dict[str, str | float]]


@app.get("/")
async def index() -> Response:
    if setup_status()["needs_setup"]:
        return RedirectResponse("/setup")
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/setup")
async def setup_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "setup.html")


@app.get("/api/course-config")
async def course_config() -> dict[str, object]:
    return public_course_config()


@app.get("/api/tools")
async def tools() -> list[dict[str, str]]:
    return list_tools()


@app.get("/api/chapters")
async def chapters() -> list[dict[str, object]]:
    return build_chapter_payload(rag_service.store.chapters())


@app.get("/api/model-options")
async def model_options() -> dict[str, object]:
    try:
        settings = get_settings()
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail={"type": "setup_required", "message": str(exc)},
        ) from exc
    chat_models = configured_model_options("chat", settings.chat_endpoint.model)
    vision_models = configured_model_options("vision", settings.vision_endpoint.model)
    return {
        "defaults": {
            "embedding": {
                "base_url": settings.embedding_endpoint.normalized_base_url,
                "model": settings.embedding_endpoint.model,
            },
            "chat": {
                "base_url": settings.chat_endpoint.normalized_base_url,
                "model": settings.chat_endpoint.model,
            },
            "vision": {
                "base_url": settings.vision_endpoint.normalized_base_url,
                "model": settings.vision_endpoint.model,
            },
        },
        "models": {
            "chat": chat_models,
            "vision": vision_models,
        },
        "limits": {"max_images": MAX_IMAGES, "max_image_mb": 5},
    }


@app.post("/api/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest) -> ChatResponse:
    try:
        settings = get_settings()
        validate_images(payload.images)
        chat_endpoint = (
            resolve_client_endpoint(
                payload.client_config.chat,
                settings.chat_endpoint,
                {
                    model["value"]
                    for model in configured_model_options("chat", settings.chat_endpoint.model)
                },
            )
            if payload.client_config and payload.client_config.chat
            else None
        )
        vision_endpoint = (
            resolve_client_endpoint(
                payload.client_config.vision,
                settings.vision_endpoint,
                {
                    model["value"]
                    for model in configured_model_options("vision", settings.vision_endpoint.model)
                },
            )
            if payload.client_config and payload.client_config.vision
            else None
        )
        answer, sources = await rag_service.answer(
            payload.question,
            chapter=payload.chapter,
            history=payload.history,
            images=payload.images,
            chat_endpoint=chat_endpoint,
            vision_endpoint=vision_endpoint,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail={"type": "model_error", "message": str(exc)},
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail={"type": "model_error", "message": f"模型服务调用失败：{exc}"},
        ) from exc

    return ChatResponse(
        answer=answer,
        sources=[
            {
                "id": source.id,
                "source": source.source,
                "title": source.title,
                "score": round(source.score, 4),
                "text": source.text[:260],
                "material_type": source.material_type,
                "chapter": source.chapter,
                "page_or_slide": source.page_or_slide,
                "source_path": source.source_path,
            }
            for source in sources
        ],
    )


@app.get("/api/setup/status")
async def api_setup_status(request: Request) -> dict[str, object]:
    require_local_request(request)
    return setup_status()


@app.post("/api/setup/course-config")
async def api_setup_course_config(
    payload: dict[str, object], request: Request
) -> dict[str, object]:
    require_local_request(request)
    return write_course_config(payload)


@app.post("/api/setup/model-config")
async def api_setup_model_config(
    payload: dict[str, object], request: Request
) -> dict[str, object]:
    require_local_request(request)
    return write_model_config(payload)


@app.get("/api/setup/model-config")
async def api_setup_get_model_config(request: Request) -> dict[str, object]:
    require_local_request(request)
    return current_model_config()


@app.post("/api/setup/test-model")
async def api_setup_test_model(
    payload: dict[str, str], request: Request
) -> dict[str, object]:
    require_local_request(request)
    kind = payload.get("kind")
    if kind not in {"embedding", "chat", "vision"}:
        raise HTTPException(status_code=400, detail="kind 必须是 embedding、chat 或 vision。")
    try:
        from app.setup import endpoint_from_payload

        return await test_model(kind, endpoint_from_payload(payload.get("endpoint")))
    except Exception as exc:
        return {"ok": False, "message": str(exc)}


@app.post("/api/setup/list-models")
async def api_setup_list_models(
    payload: dict[str, object], request: Request
) -> dict[str, object]:
    require_local_request(request)
    return await list_remote_models(payload)


@app.post("/api/setup/upload-materials")
async def api_setup_upload_materials(
    request: Request, files: list[UploadFile] = File(...)
) -> dict[str, object]:
    require_local_request(request)
    return await save_materials(files)


@app.post("/api/setup/build")
async def api_setup_build(request: Request) -> dict[str, object]:
    require_local_request(request)
    return await start_build_task(rag_service)


@app.get("/api/setup/build-status")
async def api_setup_build_status(request: Request) -> dict[str, object]:
    require_local_request(request)
    return build_state.snapshot()


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/pages", StaticFiles(directory=PAGES_DIR, html=True), name="pages")


def resolve_client_endpoint(
    config: ClientEndpointConfig, default: ModelEndpoint, allowed_models: set[str]
) -> ModelEndpoint:
    model = config.model or default.model
    if model not in allowed_models:
        raise ValueError("所选模型不在当前功能允许范围内。")
    return ModelEndpoint(
        base_url=default.base_url,
        api_key=config.api_key or default.api_key,
        model=model,
    )


def validate_images(images: list[str]) -> None:
    if len(images) > MAX_IMAGES:
        raise ValueError(f"最多只能上传 {MAX_IMAGES} 张图片。")
    for image in images:
        if not image.startswith("data:image/"):
            raise ValueError("图片必须是 data:image 格式。")
        if "," not in image:
            raise ValueError("图片 data URL 格式不正确。")
        header, data = image.split(",", 1)
        if ";base64" not in header:
            raise ValueError("图片必须使用 base64 data URL。")
        mime_type = header.removeprefix("data:").split(";", 1)[0]
        if mime_type not in ALLOWED_IMAGE_MIME_TYPES:
            raise ValueError("图片只支持 PNG、JPEG 或 WebP。")
        approx_bytes = len(data) * 3 // 4
        if approx_bytes > MAX_IMAGE_BYTES:
            raise ValueError("单张图片不能超过 5MB。")
