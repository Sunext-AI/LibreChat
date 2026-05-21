from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from bctc_mcp_server.config import get_settings
from bctc_mcp_server.tools import BctcTools, core_metric_names


settings = get_settings()
mcp = FastMCP("BCTC Financial RAG")
tools = BctcTools(settings)


@mcp.custom_route("/health", methods=["GET"])
async def health(_: Request) -> JSONResponse:
    try:
        qdrant = tools.store.health()
    except Exception as exc:
        return JSONResponse({"status": "error", "qdrant": "disconnected", "error": str(exc)}, status_code=503)
    return JSONResponse({"status": "ok", "qdrant": "connected" if qdrant else "unknown"})


@mcp.tool
def search_bctc(
    query: str,
    ticker: str | None = None,
    year: int | None = None,
    report_type: str | None = None,
    top_k: int | None = None,
) -> dict[str, object]:
    """Search OCR chunks from indexed Vietnamese annual financial reports."""
    return tools.search_bctc(query=query, ticker=ticker, year=year, report_type=report_type, top_k=top_k)


@mcp.tool
def analyze_bctc(
    ticker: str,
    year: int | None = None,
    focus: str | None = None,
    top_k: int | None = None,
) -> dict[str, object]:
    """Return a structured evidence pack for a ticker/year financial deep dive."""
    return tools.analyze_bctc(ticker=ticker, year=year, focus=focus, top_k=top_k)


@mcp.tool
def extract_bctc_metrics(
    ticker: str,
    year: int | None = None,
    metrics: list[str] | None = None,
) -> dict[str, object]:
    """Extract core BCTC metrics with citations and confidence from OCR evidence."""
    return tools.extract_bctc_metrics(ticker=ticker, year=year, metrics=metrics)


@mcp.tool
def compare_bctc(
    tickers: list[str],
    years: list[int],
    metrics: list[str] | None = None,
) -> dict[str, object]:
    """Compare one ticker across years or multiple tickers in one year, limited to 3 tickers or 4 years."""
    return tools.compare_bctc(tickers=tickers, years=years, metrics=metrics)


@mcp.tool
def list_bctc_metrics() -> dict[str, object]:
    """List supported metric keys for extract_bctc_metrics and compare_bctc."""
    return {"metrics": core_metric_names()}


def main() -> None:
    mcp.run(transport="http", host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
