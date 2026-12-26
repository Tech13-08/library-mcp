# library-mcp

I wanted my agent to be able to check if a book is available at my library. Every library catalog is a different website though, and I did not want to write a scraper for each one.

So this captures a catalog search page, trims the DOM down, and gives it to a model. The model writes a YAML config with CSS selectors from what it actually saw. Then the config gets replayed on a couple different searches and checked before anyone trusts it. If it fails, the error goes back as a repair prompt.

Turns out most libraries run one of a few catalog systems. Once a config works for one library, it becomes a template for that system. A new library on a known system just gets detected, set up from the template, and validated. No model call needed.

Right now it works on 9 libraries across 4 systems (SirsiDynix, Vega, BiblioCommons, Innovative). The MCP server can list libraries, search a catalog, set up a new library, and save a config after validation.

## Run it

```bash
make help
make list
make search LIBRARY=<library-slug> QUERY=<media-name>
make setup NAME="<library-name>" URL="<search-url-with-media-name>"
make prompt NAME="<library-name>" URL="<search-url-with-media-name>"
make save DRAFT=drafts/<library-slug>.yaml
make check CONFIG=library_configs/<library-slug>.yaml
make test
make system-test
```

setup is for a library on a known catalog system. prompt writes a prompt and draft config for an unknown system, then save validates the model-written config before putting it in library_configs/.

## Account CLI

Account support is separate from public catalog search. Public configs describe search. Account configs in `account_configs/` describe login, checkouts, holds, and write-action selectors for one library account system.

Credentials stay local. `credentials set` stores the card number and PIN in an encrypted local vault under `.library-mcp/`. The model running MCP should never see credentials, session files, vault files, or unredacted account HTML.

Current LA County account commands:

    uv run python -m src.cli account la-county
    uv run python -m src.cli checkouts la-county
    uv run python -m src.cli holds la-county
    uv run python -m src.cli place-hold la-county dune
    uv run python -m src.cli place-hold la-county dune --index 2 --pickup "Artesia Library"
    uv run python -m src.cli cancel-hold la-county --title Dune
    uv run python -m src.cli edit-pickup la-county "Artesia Library" --title Dune
    uv run python -m src.cli suspend-hold la-county --title Dune --start 2027-01-13 --end 2027-01-20

Write commands show the exact book or hold first and ask for confirmation before changing the account. After the change, they read holds back and verify the result.

Pickup branch is optional. Multi-branch systems like LA County can select a pickup library. Single-branch libraries can omit pickup selectors in account config.

Renew is not implemented yet. LA County renew selectors are already in account config, so renew can be added later without changing the config shape.

For a new account system, use the static setup prompt in `docs/account-setup-prompt.md` with redacted snapshots from `account-snapshot`, then validate the draft with `account-save`.
