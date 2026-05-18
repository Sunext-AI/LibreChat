from dataclasses import dataclass

from app.pipeline.parser import ParsedDocument


@dataclass(frozen=True)
class Chunk:
    text: str
    page: int | None = None


class DocumentChunker:
    def __init__(self, max_tokens: int = 512) -> None:
        self.max_tokens = max_tokens

    def chunk(self, document: ParsedDocument) -> list[Chunk]:
        if document.native_document is not None:
            chunks = self._docling_chunks(document.native_document)
            if chunks:
                return chunks
        return self._text_chunks(document.text)

    def _docling_chunks(self, document: object) -> list[Chunk]:
        try:
            from docling_core.transforms.chunker import HybridChunker

            chunker = HybridChunker(tokenizer="cl100k_base", max_tokens=self.max_tokens, merge_peers=True)
            return [
                Chunk(text=str(chunk.text).strip(), page=self._page_from_chunk(chunk))
                for chunk in chunker.chunk(document)
                if str(getattr(chunk, "text", "")).strip()
            ]
        except Exception:
            return []

    def _text_chunks(self, text: str) -> list[Chunk]:
        normalized = "\n".join(line.rstrip() for line in text.splitlines()).strip()
        if not normalized:
            return []

        words = normalized.split()
        chunks: list[Chunk] = []
        current: list[str] = []
        for word in words:
            current.append(word)
            if len(current) >= self.max_tokens:
                chunks.append(Chunk(text=" ".join(current)))
                current = []
        if current:
            chunks.append(Chunk(text=" ".join(current)))
        return chunks

    def _page_from_chunk(self, chunk: object) -> int | None:
        metadata = getattr(chunk, "meta", None)
        doc_items = getattr(metadata, "doc_items", []) if metadata is not None else []
        for item in doc_items:
            prov = getattr(item, "prov", []) or []
            for provenance in prov:
                page_no = getattr(provenance, "page_no", None)
                if isinstance(page_no, int):
                    return page_no
        return None

