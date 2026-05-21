from pydantic import BaseModel, Field, field_validator


class Citation(BaseModel):
    ticker: str | None = None
    year: int | None = None
    report_name: str | None = None
    source_path: str | None = None
    chunk_index: int | None = None


class SearchHit(BaseModel):
    text: str
    score: float
    ticker: str | None = None
    year: int | None = None
    report_name: str | None = None
    source_path: str | None = None
    chunk_index: int | None = None
    citation: Citation


class MetricResult(BaseModel):
    metric: str
    value: float | None
    raw_value: str | None
    unit: str | None
    period: int | None
    confidence: float
    raw_text: str | None
    citation: Citation | None = None
    missing_reason: str | None = None


class SearchResponse(BaseModel):
    query: str
    filters: dict[str, str | int | None]
    results: list[SearchHit]


class AnalyzeResponse(BaseModel):
    ticker: str
    year: int | None = None
    focus: str | None = None
    evidence_by_topic: dict[str, list[SearchHit]]
    observations: list[str]
    citations: list[Citation]


class MetricsResponse(BaseModel):
    ticker: str
    year: int | None = None
    metrics: list[MetricResult]


class CompareRow(BaseModel):
    ticker: str
    year: int
    metrics: list[MetricResult]


class CompareResponse(BaseModel):
    mode: str
    rows: list[CompareRow]
    missing_or_low_confidence: list[str]


class CompareRequest(BaseModel):
    tickers: list[str] = Field(min_length=1)
    years: list[int] = Field(min_length=1)

    @field_validator("tickers")
    @classmethod
    def validate_tickers(cls, value: list[str]) -> list[str]:
        normalized = [item.strip().upper() for item in value if item.strip()]
        if len(normalized) > 3:
            raise ValueError("compare_bctc supports at most 3 tickers")
        return normalized

    @field_validator("years")
    @classmethod
    def validate_years(cls, value: list[int]) -> list[int]:
        if len(value) > 4:
            raise ValueError("compare_bctc supports at most 4 years")
        return value

    def mode(self) -> str:
        if len(self.tickers) == 1 and len(self.years) >= 1:
            return "same_ticker_multi_year"
        if len(self.tickers) >= 1 and len(self.years) == 1:
            return "multi_ticker_same_year"
        raise ValueError("compare_bctc supports either one ticker across years or multiple tickers in one year")
