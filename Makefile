format:
	uv run ruff format src/ tests/ scripts/
	uv run ruff check --fix src/ tests/ scripts/

test:
	uv run pytest -q

system-test:
	uv run python scripts/system_test.py

CLI := uv run python -m src.cli

LIBRARY ?= cerritos-library
QUERY ?= Steelheart
NAME ?=
URL ?=
DRAFT ?=
CONFIG ?=

.PHONY: help list search setup prompt save check mcp cli

help:
	@printf '%s\n' \
		'make list' \
		'make search LIBRARY=<library-slug> QUERY=<book-title>' \
		'make setup NAME="<library-name>" URL="<search-url>"' \
		'make prompt NAME="<library-name>" URL="<search-url-with-Steelheart>"' \
		'make save DRAFT=drafts/<library-slug>.yaml' \
		'make check CONFIG=configs/<library-slug>.yaml' \
		'make mcp' \
		'make cli ARGS="<command> <args>"'

list:
	$(CLI) list

search:
	$(CLI) search "$(LIBRARY)" "$(QUERY)"

setup:
	@test -n "$(NAME)" || (echo 'usage: make setup NAME="Library Name" URL="https://..."'; exit 1)
	@test -n "$(URL)" || (echo 'usage: make setup NAME="Library Name" URL="https://..."'; exit 1)
	$(CLI) setup "$(NAME)" "$(URL)"

prompt:
	@test -n "$(NAME)" || (echo 'usage: make prompt NAME="Library Name" URL="https://...Steelheart"'; exit 1)
	@test -n "$(URL)" || (echo 'usage: make prompt NAME="Library Name" URL="https://...Steelheart"'; exit 1)
	$(CLI) prompt "$(NAME)" "$(URL)" --query "$(QUERY)"

save:
	@test -n "$(DRAFT)" || (echo 'usage: make save DRAFT=drafts/new-library.yaml'; exit 1)
	$(CLI) save "$(DRAFT)"

check:
	@test -n "$(CONFIG)" || (echo 'usage: make check CONFIG=configs/<library-slug>.yaml'; exit 1)
	$(CLI) check "$(CONFIG)"

mcp:
	uv run python -m src.mcp_server

cli:
	$(CLI) $(ARGS)
