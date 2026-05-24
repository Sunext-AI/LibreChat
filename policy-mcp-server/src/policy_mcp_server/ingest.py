#!/usr/bin/env python3
from __future__ import annotations

import os
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import QdrantClient, models

from policy_mcp_server.config import Settings
from policy_mcp_server.embeddings import EmbeddingClient


COMPANY_ROOT = "Quy trình công ty công nghệ"
FILE_ID_PREFIX = "policy-md"
CONTENT_MARKER = "## Content"
REPORT_PREFIX = "_conversion_report"
VERSION_PATTERNS = (
    re.compile(r"(?:phien\s*ban|phiên\s*bản|version|ver)\s*[:\n]?\s*([A-Za-z0-9._-]+)", re.IGNORECASE),
    re.compile(r"[_\s-]v(?:er)?\.?\s*([0-9]+(?:\.[0-9]+)*)", re.IGNORECASE),
)
DATE_PATTERNS = (
    re.compile(r"ngày\s*hiệu\s*lực\s*[:\n ]*([0-3]?\d[/-][01]?\d[/-]\d{4})", re.IGNORECASE),
    re.compile(r"([0-3]?\d[/-][01]?\d[/-]\d{4})"),
)


@dataclass(frozen=True)
class ConversionMetadata:
    source_path: str | None
    source_type: str | None
    status: str | None
    converted_at: str | None


@dataclass(frozen=True)
class PolicyMetadata:
    department: str | None
    document_type_label: str | None
    version: str | None
    source_type: str | None


@dataclass(frozen=True)
class PolicyDocument:
    relative_path: str
    title: str
    department: str | None
    document_type: str
    source_type: str | None
    status: str | None
    version: str | None
    effective_date: str | None
    source_path: str
    text: str

    @property
    def file_id(self) -> str:
        return file_id_for_path(self.relative_path)


@dataclass(frozen=True)
class Chunk:
    index: int
    text: str


@dataclass(frozen=True)
class IngestConfig:
    data_dir: Path
    max_files: int
    dry_run: bool
    settings: Settings


def env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


def load_dotenv(path: str = ".env") -> None:
    dotenv_path = Path(path)
    if not dotenv_path.exists():
        return
    for raw_line in dotenv_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line.removeprefix("export ").strip()
        key, value = line.split("=", 1)
        key = key.strip()
        if key and key not in os.environ:
            os.environ[key] = value.strip().strip('"').strip("'")


def parse_bool(value: str) -> bool:
    return value.lower() in {"1", "true", "yes", "on"}


def load_config() -> IngestConfig:
    load_dotenv(env("ENV_FILE", ".env"))
    settings = Settings()
    return IngestConfig(
        data_dir=settings.data_dir.expanduser(),
        max_files=int(env("MAX_FILES", "0")),
        dry_run=parse_bool(env("DRY_RUN", "0")),
        settings=settings,
    )


def normalize_text(text: str) -> str:
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").splitlines()]
    compact: list[str] = []
    blanks = 0
    for line in lines:
        if line.strip():
            blanks = 0
            compact.append(line)
            continue
        blanks += 1
        if blanks <= 1:
            compact.append("")
    return "\n".join(compact).strip()


def normalize_label(value: str) -> str:
    text = unicodedata.normalize("NFKD", value)
    ascii_text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", ascii_text).strip().casefold()


def clean_markdown_value(value: str) -> str:
    return value.strip().strip("`").strip()


def split_conversion_markdown(markdown: str) -> tuple[ConversionMetadata, str, str]:
    metadata_text, content = markdown, markdown
    marker_index = markdown.find(CONTENT_MARKER)
    if marker_index >= 0:
        metadata_text = markdown[:marker_index]
        content = markdown[marker_index + len(CONTENT_MARKER) :]

    title = ""
    source_path = None
    source_type = None
    status = None
    converted_at = None
    for raw_line in metadata_text.splitlines():
        line = raw_line.strip()
        if line.startswith("# ") and not title:
            title = line.removeprefix("# ").strip()
        if line.startswith("- Source:"):
            source_path = clean_markdown_value(line.split(":", 1)[1])
        elif line.startswith("- Source type:"):
            source_type = clean_markdown_value(line.split(":", 1)[1])
        elif line.startswith("- Status:"):
            status = clean_markdown_value(line.split(":", 1)[1])
        elif line.startswith("- Converted at:"):
            converted_at = clean_markdown_value(line.split(":", 1)[1])

    metadata = ConversionMetadata(
        source_path=source_path,
        source_type=source_type,
        status=status,
        converted_at=converted_at,
    )
    return metadata, title, normalize_text(content)


def file_id_for_path(relative_path: str) -> str:
    digest = uuid5(NAMESPACE_URL, f"policy-mcp:{relative_path}")
    return f"{FILE_ID_PREFIX}-{digest}"


def point_id(file_id: str, chunk_index: int) -> str:
    return str(uuid5(NAMESPACE_URL, f"policy-mcp:{file_id}:{chunk_index}"))


def discover_markdown_paths(data_dir: Path, max_files: int = 0) -> list[Path]:
    paths = sorted(
        path
        for path in data_dir.rglob("*.md")
        if path.is_file() and not path.name.startswith(REPORT_PREFIX)
    )
    return paths[:max_files] if max_files > 0 else paths


def department_from_path(relative_path: str) -> str | None:
    parts = Path(relative_path).parts
    for index, part in enumerate(parts):
        if part == COMPANY_ROOT and index + 1 < len(parts):
            return parts[index + 1]
    return parts[0] if len(parts) > 1 else None


def parse_policy_metadata(markdown: str) -> PolicyMetadata:
    department = None
    document_type_label = None
    version = None
    source_type = None
    in_section = False
    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if line == "## Policy metadata":
            in_section = True
            continue
        if line.startswith("##"):
            in_section = False
            continue
        if not in_section or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key_norm = normalize_label(key)
        value_clean = clean_markdown_value(value)
        if not value_clean:
            continue
        if key_norm in ("departments", "department"):
            department = value_clean
        elif key_norm in ("document types", "document type"):
            document_type_label = value_clean
        elif key_norm == "version":
            version = value_clean
        elif key_norm in ("source types", "source type"):
            source_type = value_clean
    return PolicyMetadata(
        department=department,
        document_type_label=document_type_label,
        version=version,
        source_type=source_type,
    )


def document_type_from_label(label: str) -> str | None:
    norm = normalize_label(label)
    if any(item in norm for item in ("bieu mau", "bieumau")):
        return "form"
    if any(item in norm for item in ("chinh sach", "quy che")):
        return "policy"
    if any(item in norm for item in ("quy dinh",)):
        return "regulation"
    if any(item in norm for item in ("quy trinh",)):
        return "procedure"
    if any(item in norm for item in ("huong dan",)):
        return "guide"
    return None


def document_type_from_path(relative_path: str, title: str) -> str:
    parts = Path(relative_path).parts
    if COMPANY_ROOT in parts:
        root_index = parts.index(COMPANY_ROOT)
        parts = parts[root_index + 1 :]
    haystack = normalize_label(f"{' '.join(parts)} {title}")
    if any(item in haystack for item in ("bieu mau", "bieumau", "bm_")):
        return "form"
    if any(item in haystack for item in ("chinh sach", "quy che", "cs_")):
        return "policy"
    if any(item in haystack for item in ("quy dinh", "qd_")):
        return "regulation"
    if any(item in haystack for item in ("quy trinh", "qt_")):
        return "procedure"
    if any(item in haystack for item in ("huong dan", "hd_")):
        return "guide"
    return "other"


def extract_version(*values: str | None) -> str | None:
    text = " ".join(value for value in values if value)
    for pattern in VERSION_PATTERNS:
        match = pattern.search(normalize_label(text) if "phiên" in pattern.pattern else text)
        if match:
            return match.group(1).strip("._-")
    return None


def extract_effective_date(text: str) -> str | None:
    for pattern in DATE_PATTERNS:
        match = pattern.search(text)
        if match:
            return match.group(1)
    return None


def document_from_path(path: Path, data_dir: Path) -> PolicyDocument:
    markdown = path.read_text(encoding="utf-8", errors="replace")
    metadata, title, content = split_conversion_markdown(markdown)
    policy_meta = parse_policy_metadata(markdown)
    relative_path = path.relative_to(data_dir).as_posix()
    source_path = metadata.source_path or relative_path.removesuffix(".md")
    title = title or Path(source_path).name

    department = policy_meta.department or department_from_path(source_path)

    document_type = (
        document_type_from_label(policy_meta.document_type_label)
        if policy_meta.document_type_label
        else None
    ) or document_type_from_path(source_path, title)

    version = policy_meta.version or extract_version(title, source_path, content[:1200])

    source_type = metadata.source_type or policy_meta.source_type

    return PolicyDocument(
        relative_path=relative_path,
        title=title,
        department=department,
        document_type=document_type,
        source_type=source_type,
        status=metadata.status,
        version=version,
        effective_date=extract_effective_date(content[:2000]),
        source_path=source_path,
        text=content,
    )


def skip_reason(path: Path, document: PolicyDocument, settings: Settings) -> str | None:
    if document.status in {"metadata_only", "empty_or_unextractable"}:
        return document.status
    if settings.max_file_size_bytes > 0 and path.stat().st_size > settings.max_file_size_bytes:
        return "file_too_large"
    if len(document.text) < settings.min_chars:
        return "text_too_short"
    return None


def metadata_prefix(document: PolicyDocument) -> str:
    fields = [
        ("Title", document.title),
        ("Department", document.department),
        ("Document type", document.document_type),
        ("Source type", document.source_type),
        ("Version", document.version),
        ("Effective date", document.effective_date),
        ("Source path", document.source_path),
    ]
    lines = [f"{label}: {value}" for label, value in fields if value]
    return "\n".join([*lines, ""])


def chunk_document(document: PolicyDocument, max_words: int) -> list[Chunk]:
    words = normalize_text(document.text).split()
    if not words:
        return []
    prefix = metadata_prefix(document)
    chunks = []
    for start in range(0, len(words), max_words):
        body = " ".join(words[start : start + max_words]).strip()
        if body:
            chunks.append(Chunk(index=len(chunks), text=f"{prefix}\n{body}"))
    return chunks


class PolicyIngestStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.client = QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key)

    def bootstrap(self) -> None:
        if not self.client.collection_exists(self.settings.collection):
            self.client.create_collection(
                collection_name=self.settings.collection,
                vectors_config=models.VectorParams(
                    size=self.settings.embedding_dimensions,
                    distance=models.Distance.COSINE,
                    on_disk=False,
                ),
            )
        for field_name, field_schema in {
            "entity_id": models.PayloadSchemaType.KEYWORD,
            "file_id": models.PayloadSchemaType.KEYWORD,
            "department": models.PayloadSchemaType.KEYWORD,
            "document_type": models.PayloadSchemaType.KEYWORD,
            "source_type": models.PayloadSchemaType.KEYWORD,
            "status": models.PayloadSchemaType.KEYWORD,
            "source_path": models.PayloadSchemaType.KEYWORD,
        }.items():
            try:
                self.client.create_payload_index(
                    collection_name=self.settings.collection,
                    field_name=field_name,
                    field_schema=field_schema,
                )
            except Exception:
                continue

    def replace_document(self, document: PolicyDocument, chunks: list[Chunk], vectors: list[list[float]]) -> int:
        delete_filter = models.Filter(
            must=[
                models.FieldCondition(key="file_id", match=models.MatchValue(value=document.file_id)),
                models.FieldCondition(key="entity_id", match=models.MatchValue(value=self.settings.entity_id)),
            ]
        )
        self.client.delete(
            collection_name=self.settings.collection,
            points_selector=models.FilterSelector(filter=delete_filter),
            wait=True,
        )
        points = [
            models.PointStruct(
                id=point_id(document.file_id, chunk.index),
                vector=vector,
                payload={
                    "file_id": document.file_id,
                    "entity_id": self.settings.entity_id,
                    "user_id": self.settings.entity_id,
                    "source": document.title,
                    "title": document.title,
                    "department": document.department,
                    "document_type": document.document_type,
                    "source_type": document.source_type,
                    "status": document.status,
                    "version": document.version,
                    "effective_date": document.effective_date,
                    "source_path": document.source_path,
                    "page": None,
                    "chunk_index": chunk.index,
                    "text": chunk.text,
                },
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        if not points:
            return 0
        self.client.upsert(collection_name=self.settings.collection, points=points, wait=True)
        return len(points)


def process_documents(config: IngestConfig) -> int:
    paths = discover_markdown_paths(config.data_dir, max_files=config.max_files)
    print(f"Discovered {len(paths)} markdown files")
    store = None if config.dry_run else PolicyIngestStore(config.settings)
    embedder = None if config.dry_run else EmbeddingClient(config.settings)
    if store is not None:
        store.bootstrap()

    done = 0
    skipped: dict[str, int] = {}
    failed: list[tuple[str, str]] = []
    for index, path in enumerate(paths, 1):
        label = path.relative_to(config.data_dir).as_posix()
        print(f"[{index}/{len(paths)}] {label}", flush=True)
        try:
            document = document_from_path(path, config.data_dir)
            reason = skip_reason(path, document, config.settings)
            if reason:
                skipped[reason] = skipped.get(reason, 0) + 1
                print(f"  skipped: {reason}")
                continue
            chunks = chunk_document(document, config.settings.chunk_words)
            if config.dry_run:
                done += 1
                print(f"  dry-run: chunks={len(chunks)} file_id={document.file_id}")
                continue
            if embedder is None or store is None:
                raise RuntimeError("Ingest dependencies are not initialized")
            vectors = embedder.embed_texts([chunk.text for chunk in chunks])
            count = store.replace_document(document, chunks, vectors)
            done += 1
            print(f"  ok: chunks={count} file_id={document.file_id}")
        except Exception as exc:
            failed.append((label, str(exc)))
            print(f"  failed: {exc}", file=sys.stderr)

    print("\nPolicy ingest summary")
    print(f"  done:    {done}")
    print(f"  skipped: {sum(skipped.values())}")
    for reason, count in sorted(skipped.items()):
        print(f"    - {reason}: {count}")
    print(f"  failed:  {len(failed)}")
    for path, error in failed[:10]:
        print(f"  - {path}: {error}")
    return 1 if failed else 0


def main() -> int:
    return process_documents(load_config())


if __name__ == "__main__":
    raise SystemExit(main())
