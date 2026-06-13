from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import ModelEndpoint, PAGES_DIR, STATIC_DIR, get_settings
from app.course import build_chapter_payload, list_tools
from app.rag import RAGService


app = FastAPI(title="Campus LAN RAG Q&A")
rag_service = RAGService()
settings = get_settings()

MAX_IMAGES = 3
MAX_IMAGE_BYTES = 5 * 1024 * 1024
ALLOWED_IMAGE_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}

CHAT_MODEL_OPTIONS = [
    {
        "value": "deepseek-chat",
        "label": "DeepSeek V3.2 (常规)",
        "mode": "非思考模式",
        "description": "通用文本处理",
    },
    {
        "value": "deepseek-reasoner",
        "label": "DeepSeek V3.2 (推理)",
        "mode": "深度思考模式",
        "description": "复杂逻辑深度推理",
    },
    {
        "value": "minimax-m2.5",
        "label": "MiniMax M2.5",
        "mode": "文本生成",
        "description": "通用文本处理",
    },
    {
        "value": "qwen3coder",
        "label": "Qwen3Coder",
        "mode": "文本生成",
        "description": "编程",
    },
]

VISION_MODEL_OPTIONS = [
    {
        "value": "qwen3vl",
        "label": "Qwen3VL",
        "mode": "多模态处理",
        "description": "图像理解",
    },
]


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
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/tools")
async def tools() -> list[dict[str, str]]:
    return list_tools()


@app.get("/api/chapters")
async def chapters() -> list[dict[str, object]]:
    return build_chapter_payload(rag_service.store.chapters())


@app.get("/api/model-options")
async def model_options() -> dict[str, object]:
    return {
        "defaults": {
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
            "chat": CHAT_MODEL_OPTIONS,
            "vision": VISION_MODEL_OPTIONS,
        },
        "limits": {"max_images": MAX_IMAGES, "max_image_mb": 5},
    }


@app.post("/api/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest) -> ChatResponse:
    try:
        validate_images(payload.images)
        chat_endpoint = (
            resolve_client_endpoint(
                payload.client_config.chat,
                settings.chat_endpoint,
                {model["value"] for model in CHAT_MODEL_OPTIONS},
            )
            if payload.client_config and payload.client_config.chat
            else None
        )
        vision_endpoint = (
            resolve_client_endpoint(
                payload.client_config.vision,
                settings.vision_endpoint,
                {model["value"] for model in VISION_MODEL_OPTIONS},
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
