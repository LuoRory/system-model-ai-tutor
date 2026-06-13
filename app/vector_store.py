from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

from app.documents import DocumentChunk, infer_chapter


INDEX_FILE = "index.json"


@dataclass(frozen=True)
class IndexedChunk:
    id: str
    source: str
    title: str
    text: str
    embedding: list[float]
    material_type: str = "reference"
    chapter: str = "通用资料"
    page_or_slide: str = ""
    source_path: str = ""


@dataclass(frozen=True)
class SearchResult:
    id: str
    source: str
    title: str
    text: str
    score: float
    material_type: str
    chapter: str
    page_or_slide: str
    source_path: str


class VectorStore:
    def __init__(self, storage_dir: Path) -> None:
        self.storage_dir = storage_dir
        self.index_path = storage_dir / INDEX_FILE
        self.items: list[IndexedChunk] = []

    def load(self) -> None:
        if not self.index_path.exists():
            self.items = []
            return
        data = json.loads(self.index_path.read_text(encoding="utf-8"))
        self.items = [normalize_indexed_chunk(item) for item in data.get("chunks", [])]

    def save(self, chunks: list[DocumentChunk], embeddings: list[list[float]]) -> None:
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.items = [
            IndexedChunk(
                id=chunk.id,
                source=chunk.source,
                title=chunk.title,
                text=chunk.text,
                embedding=embedding,
                material_type=chunk.material_type,
                chapter=chunk.chapter,
                page_or_slide=chunk.page_or_slide,
                source_path=chunk.source_path,
            )
            for chunk, embedding in zip(chunks, embeddings, strict=True)
        ]
        payload = {"chunks": [asdict(item) for item in self.items]}
        self.index_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def search(
        self, query_embedding: list[float], limit: int = 5, chapter: str | None = None
    ) -> list[SearchResult]:
        scored = [
            SearchResult(
                id=item.id,
                source=item.source,
                title=item.title,
                text=item.text,
                score=weighted_score(
                    cosine_similarity(query_embedding, item.embedding), item, chapter
                ),
                material_type=item.material_type,
                chapter=item.chapter,
                page_or_slide=item.page_or_slide,
                source_path=item.source_path or item.source,
            )
            for item in self.items
        ]
        scored.sort(key=lambda item: item.score, reverse=True)
        return scored[:limit]

    def chapters(self) -> list[str]:
        chapters = list({item.chapter for item in self.items if item.chapter})
        return chapters or ["通用资料"]


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


def weighted_score(score: float, item: IndexedChunk, chapter: str | None) -> float:
    if not chapter or chapter == "全部章节":
        return score
    if item.chapter == chapter:
        return score + 0.12
    if item.chapter == "通用资料":
        return score + 0.03
    return score


def normalize_indexed_chunk(item: dict) -> IndexedChunk:
    chunk = IndexedChunk(**item)
    inferred_chapter = infer_chapter(Path(chunk.source or chunk.title))
    chapter = chunk.chapter
    if should_use_inferred_chapter(chapter, inferred_chapter):
        chapter = inferred_chapter

    source_path = chunk.source_path or chunk.source
    material_type = chunk.material_type
    if material_type == "reference" and chunk.source.lower().endswith(".pptx"):
        material_type = "slides"

    return IndexedChunk(
        id=chunk.id,
        source=chunk.source,
        title=chunk.title,
        text=chunk.text,
        embedding=chunk.embedding,
        material_type=material_type,
        chapter=chapter,
        page_or_slide=chunk.page_or_slide,
        source_path=source_path,
    )


def should_use_inferred_chapter(current: str, inferred: str) -> bool:
    if inferred == "通用资料":
        return False
    if current in {"", "通用资料"}:
        return True
    if current.lower().startswith("lecture ") and re_match_number(current, inferred):
        return True
    return False


def re_match_number(current: str, inferred: str) -> bool:
    current_number = "".join(ch for ch in current if ch.isdigit())
    inferred_number = inferred.split("-", 1)[0] if inferred else ""
    return bool(current_number and current_number == inferred_number)
