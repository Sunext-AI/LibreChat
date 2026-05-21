import re
from dataclasses import dataclass

from bctc_mcp_server.models import Citation, MetricResult, SearchHit


@dataclass(frozen=True)
class MetricSpec:
    name: str
    keywords: tuple[str, ...]


CORE_METRICS: dict[str, MetricSpec] = {
    "revenue": MetricSpec("revenue", ("doanh thu", "doanh thu thuần", "doanh thu bán hàng")),
    "profit_after_tax": MetricSpec("profit_after_tax", ("lợi nhuận sau thuế", "lnst")),
    "total_assets": MetricSpec("total_assets", ("tổng tài sản",)),
    "liabilities": MetricSpec("liabilities", ("nợ phải trả",)),
    "equity": MetricSpec("equity", ("vốn chủ sở hữu", "vốn chủ")),
    "cash_flow": MetricSpec("cash_flow", ("lưu chuyển tiền thuần", "dòng tiền", "tiền thuần")),
}

NUMBER_PATTERN = re.compile(r"(?<!\w)-?\(?\d[\d.,\s]{2,}\)?")
UNIT_PATTERN = re.compile(r"\b(nghìn đồng|triệu đồng|tỷ đồng|đồng|vnd)\b", re.IGNORECASE)


def normalize_metric_names(metrics: list[str] | None) -> list[str]:
    if not metrics:
        return list(CORE_METRICS)
    normalized = [item.strip().lower() for item in metrics if item.strip()]
    return [item for item in normalized if item in CORE_METRICS]


def query_for_metric(ticker: str, year: int | None, metric_name: str) -> str:
    spec = CORE_METRICS[metric_name]
    parts = [ticker.upper()]
    if year:
        parts.append(str(year))
    parts.extend(spec.keywords[:2])
    return " ".join(parts)


def extract_metric(metric_name: str, hits: list[SearchHit], year: int | None = None) -> MetricResult:
    spec = CORE_METRICS[metric_name]
    best = None
    for hit in hits:
        candidate = _extract_from_text(spec, hit, year)
        if candidate and (best is None or candidate.confidence > best.confidence):
            best = candidate
    if best:
        return best
    return MetricResult(
        metric=metric_name,
        value=None,
        raw_value=None,
        unit=None,
        period=year,
        confidence=0,
        raw_text=None,
        citation=None,
        missing_reason="No matching numeric evidence found in retrieved OCR chunks",
    )


def _extract_from_text(spec: MetricSpec, hit: SearchHit, year: int | None) -> MetricResult | None:
    lines = [line.strip() for line in hit.text.splitlines() if line.strip()]
    for line in lines:
        folded = line.casefold()
        matched = [keyword for keyword in spec.keywords if keyword.casefold() in folded]
        if not matched:
            continue
        numbers = NUMBER_PATTERN.findall(line)
        if not numbers:
            continue
        raw_value = numbers[-1].strip()
        value = parse_number(raw_value)
        unit = _unit_from_line(line)
        confidence = 0.85 if len(matched) > 1 else 0.7
        if hit.year == year or year is None:
            confidence += 0.05
        return MetricResult(
            metric=spec.name,
            value=value,
            raw_value=raw_value,
            unit=unit,
            period=hit.year or year,
            confidence=min(confidence, 0.95),
            raw_text=line[:800],
            citation=hit.citation,
        )
    return None


def parse_number(raw: str) -> float | None:
    value = raw.strip().replace("(", "-").replace(")", "")
    value = re.sub(r"\s+", "", value)
    if "," in value and "." in value:
        value = value.replace(".", "").replace(",", ".")
    elif value.count(",") == 1 and value.count(".") == 0:
        value = value.replace(",", ".")
    else:
        value = value.replace(",", "").replace(".", "")
    try:
        return float(value)
    except ValueError:
        return None


def _unit_from_line(line: str) -> str | None:
    match = UNIT_PATTERN.search(line)
    return match.group(1).lower() if match else None
