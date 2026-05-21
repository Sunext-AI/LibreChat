import pytest

from policy_mcp_server.models import PolicySearchRequest


def test_policy_search_request_strips_query() -> None:
    request = PolicySearchRequest(query="  quy định sử dụng VPN  ")

    assert request.query == "quy định sử dụng VPN"


def test_policy_search_request_rejects_empty_query() -> None:
    with pytest.raises(ValueError):
        PolicySearchRequest(query="")
