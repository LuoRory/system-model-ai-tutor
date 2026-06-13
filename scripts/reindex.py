import asyncio
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from app.rag import RAGService


async def main() -> None:
    stats = await RAGService().rebuild_index()
    print(f"Indexed {stats['documents']} document(s), {stats['chunks']} chunk(s).")


if __name__ == "__main__":
    asyncio.run(main())
