format:
	uv run ruff format src/ tests/ scripts/
	uv run ruff check --fix src/ tests/ scripts/

test:
	uv run pytest -q

SYSTEM_TEST_ARGS ?=

system-test:
	uv run python -u scripts/system_test.py $(SYSTEM_TEST_ARGS)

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
		'make check CONFIG=library_configs/<library-slug>.yaml' \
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
	@test -n "$(CONFIG)" || (echo 'usage: make check CONFIG=library_configs/<library-slug>.yaml'; exit 1)
	$(CLI) check "$(CONFIG)"

mcp:
	uv run python -m src.mcp_server

cli:
	$(CLI) $(ARGS)

INDEX ?=
PICKUP ?=
TITLE ?=
HOLD_ID ?=
START ?=
END ?=

.PHONY: account checkouts holds place-hold cancel-hold edit-pickup suspend-hold unsuspend-hold

account:
	$(CLI) account "$(LIBRARY)"

checkouts:
	$(CLI) checkouts "$(LIBRARY)"

holds:
	$(CLI) holds "$(LIBRARY)"

place-hold:
	$(CLI) place-hold "$(LIBRARY)" "$(QUERY)" $(if $(INDEX),--index "$(INDEX)") $(if $(PICKUP),--pickup "$(PICKUP)")

cancel-hold:
	$(CLI) cancel-hold "$(LIBRARY)" $(if $(INDEX),--index "$(INDEX)") $(if $(TITLE),--title "$(TITLE)") $(if $(HOLD_ID),--hold-id "$(HOLD_ID)")

edit-pickup:
	@test -n "$(PICKUP)" || (echo 'usage: make edit-pickup LIBRARY=<slug> PICKUP="Branch" TITLE=<title>'; exit 1)
	$(CLI) edit-pickup "$(LIBRARY)" "$(PICKUP)" $(if $(INDEX),--index "$(INDEX)") $(if $(TITLE),--title "$(TITLE)") $(if $(HOLD_ID),--hold-id "$(HOLD_ID)")

suspend-hold:
	@test -n "$(START)" || (echo 'usage: make suspend-hold LIBRARY=<slug> START=YYYY-MM-DD END=YYYY-MM-DD TITLE=<title>'; exit 1)
	@test -n "$(END)" || (echo 'usage: make suspend-hold LIBRARY=<slug> START=YYYY-MM-DD END=YYYY-MM-DD TITLE=<title>'; exit 1)
	$(CLI) suspend-hold "$(LIBRARY)" --start "$(START)" --end "$(END)" $(if $(INDEX),--index "$(INDEX)") $(if $(TITLE),--title "$(TITLE)") $(if $(HOLD_ID),--hold-id "$(HOLD_ID)")


unsuspend-hold:
	$(CLI) unsuspend-hold "$(LIBRARY)" $(if $(INDEX),--index "$(INDEX)") $(if $(TITLE),--title "$(TITLE)") $(if $(HOLD_ID),--hold-id "$(HOLD_ID)")

.PHONY: login credentials account-snapshot account-save

login:
	$(CLI) login "$(LIBRARY)"

credentials:
	$(CLI) credentials list

account-snapshot:
	$(CLI) account-snapshot "$(LIBRARY)"

account-save:
	@test -n "$(DRAFT)" || (echo 'usage: make account-save LIBRARY=<slug> DRAFT=drafts/<slug>-account.yaml'; exit 1)
	$(CLI) account-save "$(LIBRARY)" "$(DRAFT)"
