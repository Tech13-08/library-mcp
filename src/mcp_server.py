"""MCP server exposing library catalog tools to agents"""

from mcp.server.mcpserver import MCPServer

from src import account_service as account
from src import library_service as service

mcp = MCPServer("library-mcp")


@mcp.tool()
def list_libraries() -> list[dict]:
    """List configured libraries and their catalog system"""
    return service.list_libraries()


@mcp.tool()
def search_catalog(library: str, query: str) -> list[dict]:
    """Search configured library catalog, library is slug from list_libraries, partial slug ok"""
    return service.search_catalog(library, query)


@mcp.tool()
def setup_library(name: str, search_url: str) -> dict:
    """Set up new library from search results URL containing Steelheart
    Known catalog system: config created and validated, no model needed
    Unknown system: returns compile prompt, model writes YAML, then call save_config"""
    result = service.setup_library(name, search_url)
    if result["status"] == "unknown_system":
        return result
    return {
        "status": "configured",
        "slug": result["slug"],
        "system": result["system"],
        "coverage": result["coverage"],
    }


@mcp.tool()
def save_config(yaml_text: str) -> dict:
    """Save model-written library config after live validation on two queries
    On failure returns error, fix config and call again"""
    try:
        saved = service.save_config(yaml_text)
    except Exception as e:
        return {"status": "invalid", "error": str(e)}
    return {"status": "saved", "slug": saved["slug"], "coverage": saved["coverage"]}


def _account_tool(fn, library: str) -> dict:
    """Run account read tool without exposing local session details"""
    try:
        result = dict(fn(library))
    except FileNotFoundError:
        return {
            "status": "setup_required",
            "library": library,
            "next_step": f"Run CLI account setup for {library} first",
        }
    except Exception as e:
        return {"status": "error", "library": library, "error": str(e)}

    result.pop("session", None)
    if result.get("state") != "logged_in":
        result["status"] = "login_required"
        result["next_step"] = f"Run: make login LIBRARY={library}"
    else:
        result["status"] = "ok"
    return result


@mcp.tool()
def account_status(library: str) -> dict:
    """Check whether user library account is logged in
    Use when user asks about their library account/login status
    Library is slug from list_libraries, partial slug ok, read-only"""
    return _account_tool(account.account_status, library)


@mcp.tool()
def list_checkouts(library: str) -> dict:
    """List books user currently has checked out, with due dates
    Use when user asks what they borrowed, due dates, or renewals
    Library is slug from list_libraries, partial slug ok, read-only"""
    return _account_tool(account.list_checkouts, library)


@mcp.tool()
def list_holds(library: str) -> dict:
    """List user library holds and pickup status
    Use when user asks about holds, reservations, or pickup readiness
    Library is slug from list_libraries, partial slug ok, read-only"""
    return _account_tool(account.list_holds, library)


if __name__ == "__main__":
    mcp.run()
