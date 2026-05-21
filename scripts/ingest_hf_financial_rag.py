#!/usr/bin/env python3
"""Direct-ingest a Hugging Face financial OCR pilot subset into LibreChat RAG.

This script is intentionally offline/operator-run. It updates Qdrant vectors,
Mongo File records, and the target Agent's file_search resources without
changing LibreChat chat runtime behavior.

Required env:
    AGENT_ID=agent_xxx
    MONGO_URI=mongodb://localhost:27017/LibreChat
    QDRANT_URL=http://localhost:6333
    AZURE_OPENAI_ENDPOINT=https://<resource>.openai.azure.com/
    RAG_OPENAI_API_KEY=... or AZURE_OPENAI_API_KEY=...

Optional env:
    ENV_FILE=.env
    TICKERS=FPT,HPG,VCB,TCB,MWG
    YEARS=2022,2023,2024,2025
    MAX_FILES=0
    DRY_RUN=0
    VERIFY_ONLY=0
    VERIFY_QUERY="FPT 2024 báo cáo hợp nhất doanh thu lợi nhuận"
"""

from __future__ import annotations

import json
import base64
import hashlib
import hmac
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable
from uuid import NAMESPACE_URL, uuid5


DATASET_ID = "tinixai/ocr_annual_financials"
HF_BASE_URL = "https://huggingface.co"
HF_API_BASE_URL = "https://huggingface.co/api/datasets"
DEFAULT_TICKERS = ("FPT", "HPG", "VCB", "TCB", "MWG")
DEFAULT_YEARS = (2022, 2023, 2024, 2025)
DEFAULT_COLLECTION = "librechat_shared_kb"
DEFAULT_EMBEDDING_DIMENSIONS = 1536
FILE_ID_PREFIX = "hf-financial"
USER_AGENT = "LibreChat financial RAG pilot ingester/1.0"
AGENT_ID = "agent_4D34XVILEV88N_Ih13kol"  # override with env AGENT_ID=agent_xxx


@dataclass(frozen=True)
class Config:
    agent_id: str
    tickers: tuple[str, ...]
    years: tuple[int, ...]
    max_files: int
    dry_run: bool
    verify_only: bool
    verify_query: str
    rag_api_url: str
    jwt_secret: str
    mongo_uri: str
    mongo_database: str
    qdrant_url: str
    qdrant_api_key: str | None
    collection: str
    embeddings_model: str
    embedding_dimensions: int
    embedding_batch_size: int
    chunk_tokens: int
    min_chars: int
    hf_token: str | None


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

    @property
    def filename(self) -> str:
        return f"{self.report_name}.txt"

    @property
    def bytes(self) -> int:
        return len(self.text.encode("utf-8"))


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
        if not key or key in os.environ:
            continue
        value = value.strip().strip('"').strip("'")
        os.environ[key] = value


def parse_csv(value: str, defaults: Iterable[str]) -> tuple[str, ...]:
    items = [item.strip().upper() for item in value.split(",") if item.strip()]
    return tuple(items or defaults)


def parse_years(value: str, defaults: Iterable[int]) -> tuple[int, ...]:
    years: list[int] = []
    for item in value.split(","):
        item = item.strip()
        if item:
            years.append(int(item))
    return tuple(years or defaults)


def parse_bool(value: str) -> bool:
    return value.lower() in {"1", "true", "yes", "on"}


def load_config() -> Config:
    agent_id = env("AGENT_ID", AGENT_ID)
    if not agent_id:
        raise SystemExit("Missing required env: AGENT_ID")

    return Config(
        agent_id=agent_id,
        tickers=parse_csv(env("TICKERS"), DEFAULT_TICKERS),
        years=parse_years(env("YEARS"), DEFAULT_YEARS),
        max_files=int(env("MAX_FILES", "0")),
        dry_run=parse_bool(env("DRY_RUN", "0")),
        verify_only=parse_bool(env("VERIFY_ONLY", "0")),
        verify_query=env("VERIFY_QUERY", "FPT 2024 báo cáo hợp nhất doanh thu lợi nhuận"),
        rag_api_url=env("RAG_API_URL").rstrip("/"),
        jwt_secret=env("JWT_SECRET"),
        mongo_uri=env("MONGO_URI", "mongodb://localhost:27017/LibreChat"),
        mongo_database=env("MONGO_DATABASE", "LibreChat"),
        qdrant_url=env("QDRANT_URL", "http://localhost:6333").rstrip("/"),
        qdrant_api_key=env("QDRANT_API_KEY") or None,
        collection=env("QDRANT_COLLECTION", DEFAULT_COLLECTION),
        embeddings_model=env("EMBEDDINGS_MODEL", "text-embedding-3-small"),
        embedding_dimensions=int(env("EMBEDDING_DIMENSIONS", str(DEFAULT_EMBEDDING_DIMENSIONS))),
        embedding_batch_size=int(env("EMBEDDING_BATCH_SIZE", "64")),
        chunk_tokens=int(env("CHUNK_TOKENS", "512")),
        min_chars=int(env("MIN_CHARS", "200")),
        hf_token=env("HF_TOKEN") or None,
    )


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.splitlines()]
    compact: list[str] = []
    blank_count = 0
    for line in lines:
        if line.strip():
            blank_count = 0
            compact.append(line)
            continue
        blank_count += 1
        if blank_count <= 1:
            compact.append("")
    return "\n".join(compact).strip()


def file_id_for_path(source_path: str) -> str:
    digest = uuid5(NAMESPACE_URL, f"{DATASET_ID}:{source_path}")
    return f"{FILE_ID_PREFIX}-{digest}"


def point_id(file_id: str, chunk_index: int) -> str:
    return str(uuid5(NAMESPACE_URL, f"librechat-rag:{file_id}:{chunk_index}"))


def report_name_from_path(source_path: str) -> str:
    parts = Path(source_path).parts
    if len(parts) >= 4:
        return parts[-2]
    return Path(source_path).stem.removesuffix("_extracted")


def is_selected_ocr_path(source_path: str, tickers: Iterable[str], years: Iterable[int]) -> bool:
    ticker_set = {ticker.upper() for ticker in tickers}
    year_set = {str(year) for year in years}
    parts = Path(source_path).parts
    if len(parts) < 5:
        return False
    return (
        parts[0] == "ocr_results"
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
    prefix = metadata_prefix(report)
    words = normalize_text(report.text).split()
    if not words:
        return []

    chunks: list[Chunk] = []
    for start in range(0, len(words), max_tokens):
        body = " ".join(words[start : start + max_tokens]).strip()
        if body:
            chunks.append(Chunk(index=len(chunks), text=f"{prefix}{body}"))
    return chunks


def build_qdrant_points(
    *,
    report: ReportDocument,
    chunks: list[Chunk],
    vectors: list[list[float]],
    agent_id: str,
    user_id: str,
) -> list[dict[str, object]]:
    return [
        {
            "id": point_id(report.file_id, chunk.index),
            "vector": vector,
            "payload": {
                "file_id": report.file_id,
                "user_id": user_id,
                "entity_id": agent_id,
                "source": report.filename,
                "source_path": report.source_path,
                "ticker": report.ticker,
                "year": report.year,
                "report_name": report.report_name,
                "page": None,
                "chunk_index": chunk.index,
                "text": chunk.text,
            },
        }
        for chunk, vector in zip(chunks, vectors, strict=True)
    ]


def build_mongo_file_record(report: ReportDocument, *, user_id: object, tenant_id: str | None) -> dict[str, object]:
    record: dict[str, object] = {
        "user": user_id,
        "file_id": report.file_id,
        "bytes": report.bytes,
        "filename": report.filename,
        "filepath": "vectordb",
        "object": "file",
        "embedded": True,
        "type": "text/plain",
        "context": "agents",
        "usage": 0,
        "source": "vectordb",
        "updatedAt": datetime.now(timezone.utc),
    }
    if tenant_id:
        record["tenantId"] = tenant_id
    return record


def request_json(url: str, *, token: str | None = None) -> object:
    data = request_bytes(url, token=token)
    return json.loads(data.decode("utf-8"))


def post_json(url: str, body: dict[str, object], *, token: str | None = None) -> object:
    headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as response:
        raw = response.read().decode("utf-8", "replace")
    return json.loads(raw) if raw else None


def request_text(url: str, *, token: str | None = None) -> str:
    data = request_bytes(url, token=token)
    for encoding in ("utf-8-sig", "utf-16", "cp1258", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def request_bytes(url: str, *, token: str | None = None, attempts: int = 3) -> bytes:
    headers = {"User-Agent": USER_AGENT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(req, timeout=120) as response:
                return response.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == attempts:
                raise
            time.sleep(2**attempt)
    raise RuntimeError(f"Request failed after retries: {url}")


def hf_tree_url(ticker: str) -> str:
    quoted_dataset = urllib.parse.quote(DATASET_ID, safe="/")
    path = urllib.parse.quote(f"ocr_results/{ticker}", safe="/")
    return f"{HF_API_BASE_URL}/{quoted_dataset}/tree/main/{path}?recursive=true"


def hf_resolve_url(source_path: str) -> str:
    path = urllib.parse.quote(source_path, safe="/")
    return f"{HF_BASE_URL}/datasets/{DATASET_ID}/resolve/main/{path}"


def discover_report_paths(config: Config) -> list[str]:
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


def report_from_path(source_path: str, config: Config) -> ReportDocument:
    parts = Path(source_path).parts
    text = normalize_text(request_text(hf_resolve_url(source_path), token=config.hf_token))
    return ReportDocument(
        ticker=parts[1].upper(),
        year=int(parts[2]),
        report_name=report_name_from_path(source_path),
        source_path=source_path,
        text=text,
    )


class EmbeddingClient:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.azure_endpoint = env("AZURE_OPENAI_ENDPOINT").rstrip("/")
        self.api_version = env("OPENAI_API_VERSION", "2025-04-01-preview")
        self.openai_base_url = (env("RAG_OPENAI_BASEURL") or env("OPENAI_BASE_URL")).rstrip("/")
        self.api_key = env("RAG_OPENAI_API_KEY") or env("AZURE_OPENAI_API_KEY") or env("OPENAI_API_KEY")
        if not self.api_key:
            raise SystemExit("Missing embedding API key: set RAG_OPENAI_API_KEY or AZURE_OPENAI_API_KEY")
        if not self.azure_endpoint and not self.openai_base_url:
            raise SystemExit("Missing embedding endpoint: set AZURE_OPENAI_ENDPOINT or RAG_OPENAI_BASEURL")

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        batch_size = self.config.embedding_batch_size
        for index in range(0, len(texts), batch_size):
            vectors.extend(self._embed_batch(texts[index : index + batch_size]))
        return vectors

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        body = json.dumps({"model": self.config.embeddings_model, "input": texts}).encode("utf-8")
        if self.azure_endpoint:
            url = (
                f"{self.azure_endpoint}/openai/deployments/{self.config.embeddings_model}"
                f"/embeddings?api-version={self.api_version}"
            )
            headers = {"api-key": self.api_key}
        else:
            url = f"{self.openai_base_url.rstrip('/')}/embeddings"
            headers = {"Authorization": f"Bearer {self.api_key}"}

        headers.update({"Content-Type": "application/json", "User-Agent": USER_AGENT})
        for attempt in range(1, 4):
            try:
                req = urllib.request.Request(url, data=body, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=120) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                return [item["embedding"] for item in payload["data"]]
            except urllib.error.HTTPError as exc:
                if attempt == 3 or exc.code not in {408, 429, 500, 502, 503, 504}:
                    detail = exc.read().decode("utf-8", "replace")[:500]
                    raise RuntimeError(f"Embedding request failed: HTTP {exc.code}: {detail}") from exc
            time.sleep(2**attempt)
        raise RuntimeError("Embedding request failed after retries")


class QdrantRestClient:
    def __init__(self, config: Config) -> None:
        self.config = config

    def bootstrap(self) -> None:
        if self._request("GET", f"/collections/{self.config.collection}", ok=(200, 404))[0] == 404:
            body = {
                "vectors": {
                    "size": self.config.embedding_dimensions,
                    "distance": "Cosine",
                    "on_disk": False,
                },
                "hnsw_config": {"m": 16, "ef_construct": 100},
                "optimizers_config": {"default_segment_number": 2},
            }
            self._request("PUT", f"/collections/{self.config.collection}", body=body)
        index_fields = {
            "file_id": "keyword",
            "user_id": "keyword",
            "entity_id": "keyword",
            "ticker": "keyword",
            "year": "integer",
            "report_name": "keyword",
        }
        for field_name, field_schema in index_fields.items():
            self._request(
                "PUT",
                f"/collections/{self.config.collection}/index",
                body={"field_name": field_name, "field_schema": field_schema},
                ok=(200, 409),
            )

    def replace_file_points(self, *, file_id: str, agent_id: str, points: list[dict[str, object]]) -> None:
        delete_filter = {
            "filter": {
                "must": [
                    {"key": "file_id", "match": {"value": file_id}},
                    {"key": "entity_id", "match": {"value": agent_id}},
                ]
            }
        }
        self._request(
            "POST",
            f"/collections/{self.config.collection}/points/delete?wait=true",
            body=delete_filter,
        )
        self._request(
            "PUT",
            f"/collections/{self.config.collection}/points?wait=true",
            body={"points": points},
        )

    def count_points(self, *, agent_id: str, file_id: str | None = None) -> int:
        must = [{"key": "entity_id", "match": {"value": agent_id}}]
        if file_id:
            must.append({"key": "file_id", "match": {"value": file_id}})
        _, payload = self._request(
            "POST",
            f"/collections/{self.config.collection}/points/count",
            body={"filter": {"must": must}, "exact": True},
        )
        if not isinstance(payload, dict):
            return 0
        result = payload.get("result")
        if not isinstance(result, dict):
            return 0
        count = result.get("count", 0)
        return int(count) if isinstance(count, (int, float)) else 0

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, object] | None = None,
        ok: tuple[int, ...] = (200,),
    ) -> tuple[int, object | None]:
        headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
        if self.config.qdrant_api_key:
            headers["api-key"] = self.config.qdrant_api_key
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            f"{self.config.qdrant_url}{path}",
            data=data,
            headers=headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as response:
                raw = response.read().decode("utf-8", "replace")
                return response.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            if exc.code in ok:
                return exc.code, None
            detail = exc.read().decode("utf-8", "replace")[:500]
            raise RuntimeError(f"Qdrant request failed: {method} {path}: HTTP {exc.code}: {detail}") from exc


class MongoSync:
    def __init__(self, config: Config) -> None:
        try:
            from pymongo import MongoClient
        except ImportError as exc:
            raise SystemExit("Missing dependency: install pymongo to sync Mongo records") from exc

        self.client = MongoClient(config.mongo_uri)
        self.db = self.client.get_default_database(default=config.mongo_database)
        self.agent_id = config.agent_id

    def load_agent_owner(self) -> tuple[object, str | None]:
        agent = self.db.agents.find_one({"id": self.agent_id}, {"author": 1, "tenantId": 1})
        if not agent:
            raise RuntimeError(f"Agent not found: {self.agent_id}")
        return agent["author"], agent.get("tenantId")

    def agent_file_ids(self) -> list[str]:
        agent = self.db.agents.find_one(
            {"id": self.agent_id},
            {"author": 1, "tenantId": 1, "tools": 1, "tool_resources.file_search.file_ids": 1},
        )
        if not agent:
            raise RuntimeError(f"Agent not found: {self.agent_id}")
        resource = ((agent.get("tool_resources") or {}).get("file_search") or {})
        file_ids = resource.get("file_ids") or []
        return [file_id for file_id in file_ids if isinstance(file_id, str)]

    def agent_tools(self) -> list[str]:
        agent = self.db.agents.find_one({"id": self.agent_id}, {"tools": 1})
        if not agent:
            raise RuntimeError(f"Agent not found: {self.agent_id}")
        tools = agent.get("tools") or []
        return [tool for tool in tools if isinstance(tool, str)]

    def count_attached_files_for_author(self) -> tuple[int, int]:
        agent = self.db.agents.find_one({"id": self.agent_id}, {"author": 1, "tool_resources": 1})
        if not agent:
            raise RuntimeError(f"Agent not found: {self.agent_id}")
        file_ids = self.agent_file_ids()
        if not file_ids:
            return 0, 0
        total = self.db.files.count_documents({"file_id": {"$in": file_ids}})
        owned = self.db.files.count_documents({"file_id": {"$in": file_ids}, "user": agent["author"]})
        return total, owned

    def upsert_file_and_attach(self, record: dict[str, object], file_id: str) -> None:
        now = datetime.now(timezone.utc)
        self.db.files.update_one(
            {"file_id": file_id},
            {"$set": record, "$setOnInsert": {"createdAt": now}, "$unset": {"expiresAt": ""}},
            upsert=True,
        )
        self.db.agents.update_one(
            {"id": self.agent_id, "tool_resources.file_search.file_ids": {"$exists": False}},
            {"$set": {"tool_resources.file_search.file_ids": []}},
        )
        self.db.agents.update_one(
            {"id": self.agent_id},
            {
                "$addToSet": {
                    "tools": "file_search",
                    "tool_resources.file_search.file_ids": file_id,
                }
            },
        )


def base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def make_rag_jwt(user_id: object, jwt_secret: str) -> str:
    now = datetime.now(timezone.utc)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "id": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=5)).timestamp()),
    }
    signing_input = f"{base64url(json.dumps(header, separators=(',', ':')).encode())}.{base64url(json.dumps(payload, separators=(',', ':')).encode())}"
    signature = hmac.new(jwt_secret.encode("utf-8"), signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{base64url(signature)}"


def verify_ingest(config: Config) -> int:
    mongo = MongoSync(config)
    user_id, _tenant_id = mongo.load_agent_owner()
    tools = mongo.agent_tools()
    file_ids = mongo.agent_file_ids()
    total_files, owned_files = mongo.count_attached_files_for_author()

    qdrant = QdrantRestClient(config)
    qdrant_total = qdrant.count_points(agent_id=config.agent_id)
    first_file_id = file_ids[0] if file_ids else None
    first_file_points = qdrant.count_points(agent_id=config.agent_id, file_id=first_file_id) if first_file_id else 0

    print("RAG ingest verification")
    print(f"  agent_id:                   {config.agent_id}")
    print(f"  agent tools:                {', '.join(tools) if tools else '(none)'}")
    print(f"  agent file_search file_ids: {len(file_ids)}")
    print(f"  Mongo files found:          {total_files}")
    print(f"  Mongo files owned by agent author: {owned_files}")
    print(f"  Qdrant points for agent:    {qdrant_total}")
    if first_file_id:
        print(f"  First file_id:              {first_file_id}")
        print(f"  Qdrant points for first file: {first_file_points}")

    status = 0
    if "file_search" not in tools:
        print("  ERROR: Agent tools does not include file_search")
        status = 1
    if not file_ids:
        print("  ERROR: Agent has no tool_resources.file_search.file_ids")
        status = 1
    if total_files != len(file_ids):
        print("  ERROR: Some Agent file_ids do not exist in Mongo files")
        status = 1
    if owned_files != len(file_ids):
        print("  ERROR: Some files are not owned by the Agent author; shared users will not inherit access")
        status = 1
    if qdrant_total == 0:
        print("  ERROR: No Qdrant points found for this entity_id/agent_id")
        status = 1

    if config.rag_api_url and config.jwt_secret and first_file_id:
        token = make_rag_jwt(user_id, config.jwt_secret)
        response = post_json(
            f"{config.rag_api_url}/query",
            {"file_id": first_file_id, "query": config.verify_query, "k": 5, "entity_id": config.agent_id},
            token=token,
        )
        result_count = len(response) if isinstance(response, list) else 0
        print(f"  rag-service /query results for first file: {result_count}")
        if result_count == 0:
            print("  ERROR: rag-service /query returned no chunks for the first file")
            status = 1
    else:
        print("  rag-service /query check skipped: set RAG_API_URL and JWT_SECRET to enable it")

    return status


def process_reports(config: Config) -> int:
    if config.verify_only:
        return verify_ingest(config)

    paths = discover_report_paths(config)
    print(f"Discovered {len(paths)} selected OCR files")
    if config.dry_run:
        for path in paths:
            print(path)
        return 0

    mongo = MongoSync(config)
    user_id, tenant_id = mongo.load_agent_owner()
    qdrant = QdrantRestClient(config)
    qdrant.bootstrap()
    embedder = EmbeddingClient(config)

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
            points = build_qdrant_points(
                report=report,
                chunks=chunks,
                vectors=vectors,
                agent_id=config.agent_id,
                user_id=str(user_id),
            )
            qdrant.replace_file_points(file_id=report.file_id, agent_id=config.agent_id, points=points)
            mongo.upsert_file_and_attach(
                build_mongo_file_record(report, user_id=user_id, tenant_id=tenant_id),
                report.file_id,
            )
            done += 1
            print(f"  ok: chunks={len(chunks)} file_id={report.file_id}")
        except Exception as exc:
            failed.append((path, str(exc)))
            print(f"  failed: {exc}", file=sys.stderr)

    print("\nIngest summary")
    print(f"  done:    {done}")
    print(f"  skipped: {skipped}")
    print(f"  failed:  {len(failed)}")
    for path, error in failed[:10]:
        print(f"  - {path}: {error}")
    verify_status = verify_ingest(config) if done > 0 else 0
    return 1 if failed or verify_status else 0


def main() -> int:
    load_dotenv(env("ENV_FILE", ".env"))
    config = load_config()
    return process_reports(config)


if __name__ == "__main__":
    raise SystemExit(main())
