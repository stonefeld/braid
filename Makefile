# The linters run through uvx, pinned, so local and CI agree and braid itself depends on none of them.
RUFF := uvx ruff@0.17.6
PYRIGHT := uvx basedpyright@1.40.2
SHELLCHECK := uvx --from shellcheck-py==0.11.0.1 shellcheck

.PHONY: check format lint types shellcheck test fix

check: format lint types shellcheck test

format:
	$(RUFF) format --check

lint:
	$(RUFF) check

types:
	$(PYRIGHT)

shellcheck:
	$(SHELLCHECK) --shell=sh bin/braid install.sh
	$(SHELLCHECK) test.sh

test:
	./test.sh

fix:
	$(RUFF) format
	$(RUFF) check --fix
