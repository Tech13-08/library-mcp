# library-mcp

I wanted my agent to be able to check if a book is available at my library. Every library catalog is a different website though, and I did not want to write a scraper for each one.

So this captures a catalog search page, trims the DOM down, and gives it to a model. The model writes a YAML config with CSS selectors from what it actually saw. Then the config gets replayed on a couple different searches and checked before anyone trusts it. If it fails, the error goes back as a repair prompt.

Turns out most libraries run one of a few catalog systems. Once a config works for one library, it becomes a template for that system. A new library on a known system just gets detected, set up from the template, and validated. No model call needed.

Right now it works on 9 libraries across 4 systems (SirsiDynix, Vega, BiblioCommons, Innovative). The MCP server can list libraries, search a catalog, set up a new library, and save a config after validation.

## Demo

Video coming later.

## Run it

    make help
    make list
    make search LIBRARY=<library-slug> QUERY=<media-name>
    make setup NAME="<library-name>" URL="<search-url-with-media-name>"
    make prompt NAME="<library-name>" URL="<search-url-with-media-name>"
    make save DRAFT=drafts/<library-slug>.yaml
    make check CONFIG=library_configs/<library-slug>.yaml
    make test
    make system-test

setup is for a library on a known catalog system. prompt writes a prompt and draft config for an unknown system, then save validates the model-written config before putting it in library_configs/.

## Account

Account commands are local CLI commands, separate from public catalog search:

    make account LIBRARY=<library-slug>
    make checkouts LIBRARY=<library-slug>
    make holds LIBRARY=<library-slug>
    make place-hold LIBRARY=<library-slug> QUERY=<media-name>
    make cancel-hold LIBRARY=<library-slug> TITLE=<media-name>
    make edit-pickup LIBRARY=<library-slug> PICKUP="<branch>" TITLE=<media-name>
    make suspend-hold LIBRARY=<library-slug> START=YYYY-MM-DD END=YYYY-MM-DD TITLE=<media-name>
    make unsuspend-hold LIBRARY=<library-slug> TITLE=<media-name>
    make account-snapshot LIBRARY=<library-slug>
    make account-save LIBRARY=<library-slug> DRAFT=drafts/<library-slug>-account.yaml

Credentials stay local in an encrypted vault under `.library-mcp/`. The model running MCP should never see credentials, session files, vault files, or unredacted account HTML.

MCP account tools are read-only after CLI setup: `account_status`, `list_checkouts`, and `list_holds`.
