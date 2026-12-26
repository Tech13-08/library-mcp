"""MCP server exposing library catalog tools to agents"""

from datetime import date

from mcp.server.mcpserver import MCPServer

from src import account_actions as actions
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


def _account_tool(fn, library: str, *args, **kwargs) -> dict:
    """Run account tool without exposing local session details"""
    try:
        result = dict(fn(library, *args, **kwargs))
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


def _confirm_required(action: str, **plan) -> dict:
    """Return write plan when user confirmation is missing"""
    return {
        "status": "confirmation_required",
        "action": action,
        "plan": plan,
        "next_step": "Ask user to confirm exact plan, then call again with confirm=true",
    }


@mcp.tool()
def find_hold_candidates(library: str, query: str, author: str | None = None) -> dict:
    """Find catalog editions user could place a hold on
    Query is book title only, author is separate optional author name
    Use before placing a hold so user can choose exact edition/format
    Show exact title/author matches first, preserve index and record_id for place_hold
    Library is slug from list_libraries, partial slug ok, read-only"""
    result = _account_tool(actions.search_hold_candidates, library, query)
    candidates = result.get("candidates") or []
    query_words = {word.strip(".,").lower() for word in query.split() if len(word) > 2}
    author_words = {
        word.strip(".,").lower() for word in (author or "").split() if len(word) > 2
    }

    def score(candidate):
        title = (candidate.get("title") or "").lower()
        candidate_author = (candidate.get("author") or "").lower()
        value = 0
        if title == query.lower():
            value += 100
        value += 10 * sum(word in title for word in query_words)
        value += 8 * sum(word in candidate_author for word in query_words)
        value += 20 * sum(word in candidate_author for word in author_words)
        if candidate.get("format") == "Book":
            value += 5
        return value

    ranked = sorted(candidates, key=score, reverse=True)[:8]
    for candidate in ranked:
        candidate["match_score"] = score(candidate)
    result["candidates"] = ranked
    result["candidate_count"] = len(candidates)
    return result


@mcp.tool()
def place_hold(
    library: str,
    query: str,
    index: int,
    pickup: str | None = None,
    expected_record_id: str | None = None,
    confirm: bool = False,
) -> dict:
    """Place a library hold on one candidate from find_hold_candidates
    Write action: only call with confirm=true after user confirms exact title, edition, and pickup branch"""
    if not confirm:
        return _confirm_required(
            "place_hold",
            library=library,
            query=query,
            index=index,
            pickup=pickup,
            expected_record_id=expected_record_id,
        )
    return _account_tool(
        actions.place_hold,
        library,
        query,
        index,
        pickup=pickup,
        expected_record_id=expected_record_id,
    )


@mcp.tool()
def cancel_hold(
    library: str,
    hold_id: str | None = None,
    title: str | None = None,
    confirm: bool = False,
) -> dict:
    """Cancel one existing library hold
    Write action: only call with confirm=true after user confirms exact hold
    Prefer hold_id from list_holds"""
    if not confirm:
        return _confirm_required("cancel_hold", library=library, hold_id=hold_id, title=title)
    return _account_tool(actions.cancel_hold, library, title=title, hold_id=hold_id)


@mcp.tool()
def edit_hold_pickup(
    library: str,
    pickup: str,
    hold_id: str | None = None,
    title: str | None = None,
    confirm: bool = False,
) -> dict:
    """Change pickup branch for one existing library hold
    Write action: only call with confirm=true after user confirms exact hold and new pickup branch
    Prefer hold_id from list_holds"""
    if not confirm:
        return _confirm_required(
            "edit_hold_pickup",
            library=library,
            pickup=pickup,
            hold_id=hold_id,
            title=title,
        )
    return _account_tool(
        actions.edit_hold_pickup,
        library,
        pickup,
        title=title,
        hold_id=hold_id,
    )


@mcp.tool()
def suspend_hold(
    library: str,
    start: str,
    end: str,
    hold_id: str | None = None,
    title: str | None = None,
    confirm: bool = False,
) -> dict:
    """Suspend one library hold between ISO dates YYYY-MM-DD
    Write action: only call with confirm=true after user confirms exact hold and dates
    Prefer hold_id from list_holds"""
    if not confirm:
        return _confirm_required(
            "suspend_hold",
            library=library,
            start=start,
            end=end,
            hold_id=hold_id,
            title=title,
        )
    return _account_tool(
        actions.suspend_hold,
        library,
        date.fromisoformat(start),
        date.fromisoformat(end),
        title=title,
        hold_id=hold_id,
    )


@mcp.tool()
def unsuspend_hold(
    library: str,
    hold_id: str | None = None,
    title: str | None = None,
    confirm: bool = False,
) -> dict:
    """Remove suspension from one library hold
    Write action: only call with confirm=true after user confirms exact hold
    Prefer hold_id from list_holds"""
    if not confirm:
        return _confirm_required(
            "unsuspend_hold",
            library=library,
            hold_id=hold_id,
            title=title,
        )
    return _account_tool(actions.unsuspend_hold, library, title=title, hold_id=hold_id)


if __name__ == "__main__":
    mcp.run()
