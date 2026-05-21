from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from policy_mcp_server.config import get_settings
from policy_mcp_server.tools import PolicyTools


settings = get_settings()
mcp = FastMCP("Company Policy RAG")
tools = PolicyTools(settings)


@mcp.custom_route("/health", methods=["GET"])
async def health(_: Request) -> JSONResponse:
    try:
        qdrant = tools.store.health()
    except Exception as exc:
        return JSONResponse({"status": "error", "qdrant": "disconnected", "error": str(exc)}, status_code=503)
    return JSONResponse({"status": "ok", "qdrant": "connected" if qdrant else "unknown"})


@mcp.tool
def search_policy(
    query: str,
    department: str | None = None,
    document_type: str | None = None,
    source_type: str | None = None,
    top_k: int | None = None,
) -> dict[str, object]:
    """Search indexed internal company policy/procedure Markdown chunks with citations."""
    return tools.search_policy(
        query=query,
        department=department,
        document_type=document_type,
        source_type=source_type,
        top_k=top_k,
    )


@mcp.tool
def list_policy_filters() -> dict[str, object]:
    """List departments, document types, source types, and status counts available in the policy index."""
    return tools.list_policy_filters()


@mcp.tool
def get_policy_document(source_path: str) -> dict[str, object]:
    """Return metadata and indexed chunks for one exact policy source path."""
    return tools.get_policy_document(source_path)


def main() -> None:
    mcp.run(transport="http", host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
