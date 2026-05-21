from bctc_mcp_server.metrics import extract_metric, normalize_metric_names, parse_number
from bctc_mcp_server.models import Citation, SearchHit


def test_normalize_metric_names_filters_unknown_values() -> None:
    assert normalize_metric_names(["revenue", "unknown", "equity"]) == ["revenue", "equity"]


def test_parse_number_handles_vietnamese_separators() -> None:
    assert parse_number("1.234.567") == 1234567
    assert parse_number("1.234,56") == 1234.56
    assert parse_number("(123.456)") == -123456


def test_extract_metric_returns_best_cited_candidate() -> None:
    hit = SearchHit(
        text="Doanh thu thuần năm 2024 đạt 12.345 triệu đồng",
        score=0.91,
        ticker="FPT",
        year=2024,
        report_name="FPT_2024",
        source_path="ocr_results/FPT/2024/report/file_extracted.txt",
        chunk_index=7,
        citation=Citation(
            ticker="FPT",
            year=2024,
            report_name="FPT_2024",
            source_path="ocr_results/FPT/2024/report/file_extracted.txt",
            chunk_index=7,
        ),
    )

    metric = extract_metric("revenue", [hit], 2024)

    assert metric.metric == "revenue"
    assert metric.value == 12345
    assert metric.unit == "triệu đồng"
    assert metric.citation is not None
    assert metric.citation.chunk_index == 7


def test_extract_metric_returns_missing_result_without_candidate() -> None:
    hit = SearchHit(
        text="Không có dòng chỉ tiêu phù hợp",
        score=0.8,
        citation=Citation(),
    )

    metric = extract_metric("revenue", [hit], 2024)

    assert metric.value is None
    assert metric.confidence == 0
    assert metric.missing_reason
