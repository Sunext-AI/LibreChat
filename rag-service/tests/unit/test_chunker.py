from app.pipeline.chunker import DocumentChunker
from app.pipeline.parser import ParsedDocument


def test_text_chunker_splits_by_max_tokens() -> None:
    chunker = DocumentChunker(max_tokens=3)
    chunks = chunker.chunk(ParsedDocument("one two three four five"))

    assert [chunk.text for chunk in chunks] == ["one two three", "four five"]

