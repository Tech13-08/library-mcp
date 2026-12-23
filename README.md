# library-mcp

I wanted my agent to be able to check if a book is available at my library. Every library catalog is a different website though, and I did not want to write a scraper for each one.

So this captures a catalog search page, trims the DOM down, and gives it to a model. The model writes a YAML config with CSS selectors from what it actually saw. Then the config gets replayed on a couple different searches and checked before anyone trusts it. If it fails, the error goes back as a repair prompt.

Turns out most libraries run one of a few catalog systems. Once a config works for one library, it becomes a template for that system. A new library on a known system just gets detected, set up from the template, and validated. No model call needed.

Right now it works on 9 libraries across 4 systems (SirsiDynix, Vega, BiblioCommons, Innovative). The MCP server can list libraries, search a catalog, set up a new library, and save a config after validation.
