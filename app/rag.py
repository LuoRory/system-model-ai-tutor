from __future__ import annotations

import asyncio

from app.config import KNOWLEDGE_DIR, STORAGE_DIR, get_settings
from app.documents import build_chunks
from app.llm_client import OpenAICompatibleClient
from app.vector_store import SearchResult, VectorStore


ChatHistoryItem = dict[str, str]


class RAGService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.store = VectorStore(STORAGE_DIR)
        self.store.load()

    async def rebuild_index(self) -> dict[str, int]:
        chunks = build_chunks(KNOWLEDGE_DIR)
        if not chunks:
            self.store.save([], [])
            return {"documents": 0, "chunks": 0}

        client = OpenAICompatibleClient(self.settings, self.settings.embedding_endpoint)
        embeddings: list[list[float]] = []
        batch_size = 32
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            embeddings.extend(await client.embed([chunk.text for chunk in batch]))
        self.store.save(chunks, embeddings)
        documents = len({chunk.source for chunk in chunks})
        return {"documents": documents, "chunks": len(chunks)}

    async def answer(
        self,
        question: str,
        chapter: str | None = None,
        history: list[ChatHistoryItem] | None = None,
        images: list[str] | None = None,
        chat_endpoint=None,
        vision_endpoint=None,
    ) -> tuple[str, list[SearchResult]]:
        images = images or []
        if not question.strip() and not images:
            raise ValueError("问题不能为空。")
        if not self.store.items:
            raise RuntimeError("知识库索引为空，请在部署机器运行 python -m app.rag 重建索引。")

        embedding_client = OpenAICompatibleClient(self.settings, self.settings.embedding_endpoint)
        answer_question = question
        image_summary = ""
        if images:
            vision_client = OpenAICompatibleClient(
                self.settings, vision_endpoint or self.settings.vision_endpoint
            )
            image_summary = await vision_client.describe_images(question, images)
            answer_question = "\n".join([question.strip(), image_summary]).strip()

        query_embedding = (await embedding_client.embed([answer_question]))[0]
        results = self.store.search(query_embedding, limit=5, chapter=chapter)
        context = format_context(results)
        if images:
            vision_client = OpenAICompatibleClient(
                self.settings, vision_endpoint or self.settings.vision_endpoint
            )
            answer = await vision_client.vision_answer(
                question=question,
                image_summary=image_summary,
                images=images,
                context=context,
                chapter=chapter,
                history=history or [],
            )
        else:
            chat_client = OpenAICompatibleClient(
                self.settings, chat_endpoint or self.settings.chat_endpoint
            )
            answer = await chat_client.chat(
                question, context, chapter=chapter, history=history or []
            )
        return answer, results


def format_context(results: list[SearchResult]) -> str:
    sections = []
    for index, result in enumerate(results, start=1):
        sections.append(
            f"[{index}] 资料：{result.title}；章节：{result.chapter}；位置："
            f"{result.page_or_slide or '全文'}；路径：{result.source_path}\n{result.text}"
        )
    return "\n\n".join(sections)


async def _main() -> None:
    stats = await RAGService().rebuild_index()
    print(f"Indexed {stats['documents']} document(s), {stats['chunks']} chunk(s).")


if __name__ == "__main__":
    asyncio.run(_main())
