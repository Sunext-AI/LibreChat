#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import QdrantClient, models

from bctc_mcp_server.config import Settings
from bctc_mcp_server.embeddings import EmbeddingClient


DATASET_ID = "tinixai/ocr_annual_financials"
HF_BASE_URL = "https://huggingface.co"
HF_API_BASE_URL = "https://huggingface.co/api/datasets"
DEFAULT_TICKERS = ("FPT", "HPG", "VCB", "TCB", "MWG")
DEFAULT_YEARS = (2022, 2023, 2024, 2025)
FILE_ID_PREFIX = "hf-bctc"
USER_AGENT = "LibreChat BCTC MCP ingester/1.0"


@dataclass(frozen=True)
class IngestConfig:
    tickers: tuple[str, ...]
    years: tuple[int, ...]
    max_files: int
    dry_run: bool
    chunk_tokens: int
    min_chars: int
    hf_token: str | None
    settings: Settings


@dataclass(frozen=True)
class ReportDocument:
    ticker: str
    year: int
    report_name: str
    source_path: str
    text: str

    @property
    def file_id(self) -> str:
        return file_id_for_path(self.source_path)


@dataclass(frozen=True)
class Chunk:
    index: int
    text: str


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


def parse_csv(value: str, defaults: Iterable[str]) -> tuple[str, ...]:
    items = [item.strip().upper() for item in value.split(",") if item.strip()]
    return tuple(items or defaults)


def parse_years(value: str, defaults: Iterable[int]) -> tuple[int, ...]:
    years = [int(item.strip()) for item in value.split(",") if item.strip()]
    return tuple(years or defaults)


def parse_bool(value: str) -> bool:
    return value.lower() in {"1", "true", "yes", "on"}


def load_config() -> IngestConfig:
    load_dotenv(env("ENV_FILE", ".env"))
    return IngestConfig(
        tickers=parse_csv(env("TICKERS"), DEFAULT_TICKERS),
        years=parse_years(env("YEARS"), DEFAULT_YEARS),
        max_files=int(env("MAX_FILES", "0")),
        dry_run=parse_bool(env("DRY_RUN", "0")),
        chunk_tokens=int(env("CHUNK_TOKENS", "512")),
        min_chars=int(env("MIN_CHARS", "200")),
        hf_token=env("HF_TOKEN") or None,
        settings=Settings(),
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


def file_id_for_path(source_path: str) -> str:
    digest = uuid5(NAMESPACE_URL, f"{DATASET_ID}:{source_path}")
    return f"{FILE_ID_PREFIX}-{digest}"


def point_id(file_id: str, chunk_index: int) -> str:
    return str(uuid5(NAMESPACE_URL, f"bctc-mcp:{file_id}:{chunk_index}"))


def report_name_from_path(source_path: str) -> str:
    parts = Path(source_path).parts
    return parts[-2] if len(parts) >= 4 else Path(source_path).stem.removesuffix("_extracted")


def is_selected_ocr_path(source_path: str, tickers: Iterable[str], years: Iterable[int]) -> bool:
    ticker_set = {ticker.upper() for ticker in tickers}
    year_set = {str(year) for year in years}
    parts = Path(source_path).parts
    return (
        len(parts) >= 5
        and parts[0] == "ocr_results"
        and parts[1].upper() in ticker_set
        and parts[2] in year_set
        and source_path.endswith("_extracted.txt")
    )


def metadata_prefix(report: ReportDocument) -> str:
    return "\n".join(
        [
            f"Ticker: {report.ticker}",
            f"Year: {report.year}",
            f"Report: {report.report_name}",
            f"Source path: {report.source_path}",
            "",
        ]
    )


def chunk_report(report: ReportDocument, max_tokens: int) -> list[Chunk]:
    words = normalize_text(report.text).split()
    if not words:
        return []
    prefix = metadata_prefix(report)
    chunks = []
    for start in range(0, len(words), max_tokens):
        body = " ".join(words[start : start + max_tokens]).strip()
        if body:
            chunks.append(Chunk(index=len(chunks), text=f"{prefix}{body}"))
    return chunks


def hf_tree_url(ticker: str) -> str:
    quoted_dataset = urllib.parse.quote(DATASET_ID, safe="/")
    path = urllib.parse.quote(f"ocr_results/{ticker}", safe="/")
    return f"{HF_API_BASE_URL}/{quoted_dataset}/tree/main/{path}?recursive=true"


def hf_resolve_url(source_path: str) -> str:
    path = urllib.parse.quote(source_path, safe="/")
    return f"{HF_BASE_URL}/datasets/{DATASET_ID}/resolve/main/{path}"


def request_bytes(url: str, *, token: str | None = None, attempts: int = 3) -> bytes:
    headers = {"User-Agent": USER_AGENT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return response.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == attempts:
                raise
            time.sleep(2**attempt)
    raise RuntimeError(f"Request failed after retries: {url}")


def request_json(url: str, *, token: str | None = None) -> object:
    return json.loads(request_bytes(url, token=token).decode("utf-8"))


def request_text(url: str, *, token: str | None = None) -> str:
    data = request_bytes(url, token=token)
    for encoding in ("utf-8-sig", "utf-16", "cp1258", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def discover_report_paths(config: IngestConfig) -> list[str]:
    paths: list[str] = []
    for ticker in config.tickers:
        if config.max_files > 0 and len(paths) >= config.max_files:
            break
        data = request_json(hf_tree_url(ticker), token=config.hf_token)
        if not isinstance(data, list):
            continue
        selected = [
            item["path"]
            for item in data
            if isinstance(item, dict)
            and item.get("type") == "file"
            and isinstance(item.get("path"), str)
            and is_selected_ocr_path(item["path"], config.tickers, config.years)
        ]
        paths.extend(selected)
    unique = sorted(set(paths))
    return unique[: config.max_files] if config.max_files > 0 else unique


def report_from_path(source_path: str, config: IngestConfig) -> ReportDocument:
    parts = Path(source_path).parts
    text = normalize_text(request_text(hf_resolve_url(source_path), token=config.hf_token))
    return ReportDocument(
        ticker=parts[1].upper(),
        year=int(parts[2]),
        report_name=report_name_from_path(source_path),
        source_path=source_path,
        text=text,
    )


class BctcIngestStore:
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
            "ticker": models.PayloadSchemaType.KEYWORD,
            "year": models.PayloadSchemaType.INTEGER,
            "report_name": models.PayloadSchemaType.KEYWORD,
            "file_id": models.PayloadSchemaType.KEYWORD,
        }.items():
            try:
                self.client.create_payload_index(
                    collection_name=self.settings.collection,
                    field_name=field_name,
                    field_schema=field_schema,
                )
            except Exception:
                continue

    def replace_report(self, report: ReportDocument, chunks: list[Chunk], vectors: list[list[float]]) -> int:
        delete_filter = models.Filter(
            must=[
                models.FieldCondition(key="file_id", match=models.MatchValue(value=report.file_id)),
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
                id=point_id(report.file_id, chunk.index),
                vector=vector,
                payload={
                    "file_id": report.file_id,
                    "entity_id": self.settings.entity_id,
                    "user_id": self.settings.entity_id,
                    "source": f"{report.report_name}.txt",
                    "ticker": report.ticker,
                    "year": report.year,
                    "report_name": report.report_name,
                    "source_path": report.source_path,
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


def process_reports(config: IngestConfig) -> int:
    paths = discover_report_paths(config)
    print(f"Discovered {len(paths)} selected OCR files")
    if config.dry_run:
        for path in paths:
            print(path)
        return 0

    store = BctcIngestStore(config.settings)
    store.bootstrap()
    embedder = EmbeddingClient(config.settings)

    done = 0
    skipped = 0
    failed: list[tuple[str, str]] = []
    for index, path in enumerate(paths, 1):
        print(f"[{index}/{len(paths)}] {path}", flush=True)
        try:
            report = report_from_path(path, config)
            if len(report.text) < config.min_chars:
                skipped += 1
                print("  skipped: text too short")
                continue
            chunks = chunk_report(report, config.chunk_tokens)
            vectors = embedder.embed_texts([chunk.text for chunk in chunks])
            count = store.replace_report(report, chunks, vectors)
            done += 1
            print(f"  ok: chunks={count} file_id={report.file_id}")
        except Exception as exc:
            failed.append((path, str(exc)))
            print(f"  failed: {exc}", file=sys.stderr)

    print("\nBCTC ingest summary")
    print(f"  done:    {done}")
    print(f"  skipped: {skipped}")
    print(f"  failed:  {len(failed)}")
    for path, error in failed[:10]:
        print(f"  - {path}: {error}")
    return 1 if failed else 0


def main() -> int:
    return process_reports(load_config())


if __name__ == "__main__":
    raise SystemExit(main())
