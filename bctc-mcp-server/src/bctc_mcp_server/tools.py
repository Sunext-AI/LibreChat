from bctc_mcp_server.config import Settings, get_settings
from bctc_mcp_server.embeddings import EmbeddingClient
from bctc_mcp_server.metrics import CORE_METRICS, extract_metric, normalize_metric_names, query_for_metric
from bctc_mcp_server.models import (
    AnalyzeResponse,
    CompareRequest,
    CompareResponse,
    CompareRow,
    MetricsResponse,
    SearchResponse,
)
from bctc_mcp_server.qdrant import BctcQdrantStore


TOPIC_QUERIES = {
    "revenue_profit": "doanh thu lợi nhuận sau thuế kết quả kinh doanh",
    "balance_sheet": "tổng tài sản nợ phải trả vốn chủ sở hữu",
    "cash_flow": "lưu chuyển tiền thuần dòng tiền hoạt động kinh doanh",
    "risk": "rủi ro biến động thuyết minh nguyên nhân",
}


class BctcTools:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._embedder: EmbeddingClient | None = None
        self._store: BctcQdrantStore | None = None

    @property
    def embedder(self) -> EmbeddingClient:
        if self._embedder is None:
            self._embedder = EmbeddingClient(self.settings)
        return self._embedder

    @property
    def store(self) -> BctcQdrantStore:
        if self._store is None:
            self._store = BctcQdrantStore(self.settings)
        return self._store

    def search_bctc(
        self,
        query: str,
        ticker: str | None = None,
        year: int | None = None,
        report_type: str | None = None,
        top_k: int | None = None,
    ) -> dict[str, object]:
        limit = self._limit(top_k)
        enriched_query = " ".join(str(item) for item in (ticker, year, report_type, query) if item)
        vector = self.embedder.embed_query(enriched_query)
        results = self.store.search(
            vector=vector,
            limit=limit,
            ticker=ticker,
            year=year,
            report_type=report_type,
        )
        return SearchResponse(
            query=query,
            filters={"ticker": ticker.upper() if ticker else None, "year": year, "report_type": report_type},
            results=results,
        ).model_dump()

    def analyze_bctc(
        self,
        ticker: str,
        year: int | None = None,
        focus: str | None = None,
        top_k: int | None = None,
    ) -> dict[str, object]:
        limit = self._limit(top_k)
        topics = {"focus": focus} if focus else TOPIC_QUERIES
        evidence = {}
        citations = []
        observations = []
        for topic, topic_query in topics.items():
            query = f"{ticker.upper()} {year or ''} {topic_query}".strip()
            vector = self.embedder.embed_query(query)
            hits = self.store.search(vector=vector, limit=limit, ticker=ticker, year=year)
            evidence[topic] = hits
            citations.extend(hit.citation for hit in hits)
            if hits:
                observations.append(f"{topic}: found {len(hits)} supporting OCR chunks; use citations before making claims.")
            else:
                observations.append(f"{topic}: no supporting OCR chunks found.")
        return AnalyzeResponse(
            ticker=ticker.upper(),
            year=year,
            focus=focus,
            evidence_by_topic=evidence,
            observations=observations,
            citations=citations,
        ).model_dump()

    def extract_bctc_metrics(
        self,
        ticker: str,
        year: int | None = None,
        metrics: list[str] | None = None,
    ) -> dict[str, object]:
        metric_names = normalize_metric_names(metrics)
        results = []
        for metric_name in metric_names:
            query = query_for_metric(ticker, year, metric_name)
            vector = self.embedder.embed_query(query)
            hits = self.store.search(vector=vector, limit=self.settings.default_top_k, ticker=ticker, year=year)
            results.append(extract_metric(metric_name, hits, year))
        return MetricsResponse(ticker=ticker.upper(), year=year, metrics=results).model_dump()

    def compare_bctc(
        self,
        tickers: list[str],
        years: list[int],
        metrics: list[str] | None = None,
    ) -> dict[str, object]:
        request = CompareRequest(tickers=tickers, years=years)
        mode = request.mode()
        metric_names = normalize_metric_names(metrics)
        rows = []
        warnings = []
        for ticker in request.tickers:
            for year in request.years:
                response = self.extract_bctc_metrics(ticker=ticker, year=year, metrics=metric_names)
                row_metrics = response["metrics"]
                rows.append(CompareRow(ticker=ticker, year=year, metrics=row_metrics))
                for metric in row_metrics:
                    confidence = metric.get("confidence") if isinstance(metric, dict) else metric.confidence
                    metric_name = metric.get("metric") if isinstance(metric, dict) else metric.metric
                    if confidence is None or confidence < 0.6:
                        warnings.append(f"{ticker} {year} {metric_name}: missing or low-confidence evidence")
        return CompareResponse(mode=mode, rows=rows, missing_or_low_confidence=warnings).model_dump()

    def _limit(self, top_k: int | None) -> int:
        if top_k is None:
            return self.settings.default_top_k
        return max(1, min(top_k, self.settings.max_top_k))


def core_metric_names() -> list[str]:
    return list(CORE_METRICS)
