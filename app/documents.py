from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

from pptx import Presentation
from pypdf import PdfReader

SUPPORTED_EXTENSIONS = {".txt", ".md", ".html", ".htm", ".pptx", ".pdf"}


@dataclass(frozen=True)
class DocumentChunk:
    id: str
    source: str
    title: str
    text: str
    material_type: str
    chapter: str
    page_or_slide: str
    source_path: str


class _HTMLTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.title_parts: list[str] = []
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "title":
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if not text:
            return
        if self._in_title:
            self.title_parts.append(text)
        self.parts.append(text)

    @property
    def text(self) -> str:
        return "\n".join(self.parts)

    @property
    def title(self) -> str:
        return " ".join(self.title_parts).strip()


@dataclass(frozen=True)
class DocumentUnit:
    path: Path
    title: str
    text: str
    material_type: str
    chapter: str
    page_or_slide: str


def load_supported_files(knowledge_dir: Path) -> list[DocumentUnit]:
    if not knowledge_dir.exists():
        return []

    loaded: list[DocumentUnit] = []
    for path in sorted(knowledge_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        loaded.extend(load_document_units(path, knowledge_dir))
    return loaded


def load_document_units(path: Path, knowledge_dir: Path) -> list[DocumentUnit]:
    suffix = path.suffix.lower()
    material_type = infer_material_type(path, knowledge_dir)
    chapter = infer_chapter(path)

    if suffix == ".pptx":
        return load_pptx_units(path, material_type, chapter)
    if suffix == ".pdf":
        return load_pdf_units(path, material_type, chapter)

    raw = path.read_text(encoding="utf-8", errors="ignore")
    title = path.stem
    if suffix in {".html", ".htm"}:
        parser = _HTMLTextParser()
        parser.feed(raw)
        raw = parser.text
        title = parser.title or title
    return [
        DocumentUnit(
            path=path,
            title=title,
            text=normalize_text(raw),
            material_type=material_type,
            chapter=chapter,
            page_or_slide="",
        )
    ]


def load_pptx_units(path: Path, material_type: str, chapter: str) -> list[DocumentUnit]:
    presentation = Presentation(str(path))
    units: list[DocumentUnit] = []
    for slide_number, slide in enumerate(presentation.slides, start=1):
        texts: list[str] = []
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text:
                texts.append(shape.text)
        text = normalize_text("\n".join(texts))
        if text:
            units.append(
                DocumentUnit(
                    path=path,
                    title=path.stem,
                    text=text,
                    material_type=material_type,
                    chapter=chapter,
                    page_or_slide=f"幻灯片 {slide_number}",
                )
            )
    return units


def load_pdf_units(path: Path, material_type: str, chapter: str) -> list[DocumentUnit]:
    reader = PdfReader(str(path))
    units: list[DocumentUnit] = []
    for page_number, page in enumerate(reader.pages, start=1):
        text = normalize_text(page.extract_text() or "")
        if text:
            units.append(
                DocumentUnit(
                    path=path,
                    title=path.stem,
                    text=text,
                    material_type=material_type,
                    chapter=chapter,
                    page_or_slide=f"第 {page_number} 页",
                )
            )
    return units


def infer_material_type(path: Path, knowledge_dir: Path) -> str:
    relative = path.relative_to(knowledge_dir).as_posix().lower()
    if "/slides/" in f"/{relative}" or path.suffix.lower() == ".pptx":
        return "slides"
    if "/reference/" in f"/{relative}":
        return "reference"
    if "大纲" in path.stem or "syllabus" in path.stem.lower():
        return "syllabus"
    return "reference"


def infer_chapter(path: Path) -> str:
    name = path.stem
    lecture_match = re.search(
        r"lecture[\s._\-]*([0-9]+)[\s._\-]*(.*)$", name, flags=re.IGNORECASE
    )
    if lecture_match:
        number = lecture_match.group(1)
        topic = clean_chapter_topic(lecture_match.group(2))
        return f"{number}-{topic}" if topic else number

    patterns = [
        r"第\s*([一二三四五六七八九十百\d]+)\s*[章节讲]",
        r"chapter\s*([0-9]+)",
        r"ch\s*([0-9]+)",
        r"^([0-9]{1,2})[._\- ]",
    ]
    for pattern in patterns:
        template = "第{value}章"
        if isinstance(pattern, tuple):
            pattern, template = pattern
        match = re.search(pattern, name, flags=re.IGNORECASE)
        if match:
            value = match.group(1)
            return template.format(value=value)
    return "通用资料"


def clean_chapter_topic(text: str) -> str:
    text = re.sub(r"^[\s._\-]+", "", text)
    text = re.sub(r"[\s._\-]+$", "", text)
    text = re.sub(r"[\s_]+", " ", text)
    return text


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def chunk_text(text: str, chunk_size: int = 900, overlap: int = 160) -> list[str]:
    if len(text) <= chunk_size:
        return [text] if text else []

    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        window = text[start:end]
        split_at = max(window.rfind("\n\n"), window.rfind("。"), window.rfind(". "))
        if split_at > chunk_size * 0.55 and end < len(text):
            end = start + split_at + 1
            window = text[start:end]
        chunks.append(window.strip())
        if end >= len(text):
            break
        start = max(0, end - overlap)
    return [chunk for chunk in chunks if chunk]


def build_chunks(knowledge_dir: Path) -> list[DocumentChunk]:
    chunks: list[DocumentChunk] = []
    for unit in load_supported_files(knowledge_dir):
        relative_source = unit.path.relative_to(knowledge_dir).as_posix()
        for index, chunk in enumerate(chunk_text(unit.text), start=1):
            chunks.append(
                DocumentChunk(
                    id=f"{relative_source}#{unit.page_or_slide or 'part'}-{index}",
                    source=relative_source,
                    title=unit.title,
                    text=chunk,
                    material_type=unit.material_type,
                    chapter=unit.chapter,
                    page_or_slide=unit.page_or_slide,
                    source_path=relative_source,
                )
            )
    return chunks
