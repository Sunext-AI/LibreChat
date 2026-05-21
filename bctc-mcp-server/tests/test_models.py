import pytest

from bctc_mcp_server.models import CompareRequest


def test_compare_request_supports_same_ticker_multi_year() -> None:
    request = CompareRequest(tickers=["fpt"], years=[2022, 2023, 2024])
    assert request.tickers == ["FPT"]
    assert request.mode() == "same_ticker_multi_year"


def test_compare_request_supports_multi_ticker_same_year() -> None:
    request = CompareRequest(tickers=["FPT", "MWG", "HPG"], years=[2024])
    assert request.mode() == "multi_ticker_same_year"


def test_compare_request_rejects_large_ticker_set() -> None:
    with pytest.raises(ValueError):
        CompareRequest(tickers=["FPT", "MWG", "HPG", "VCB"], years=[2024])


def test_compare_request_rejects_matrix_compare() -> None:
    request = CompareRequest(tickers=["FPT", "MWG"], years=[2023, 2024])
    with pytest.raises(ValueError):
        request.mode()
