.PHONY: check sync format-check typecheck shellcheck test

UV_SYNC = uv sync --locked --extra dev --group build --no-build
UV_RUN = uv run --no-sync

check: format-check typecheck shellcheck test

sync:
	$(UV_SYNC) --no-install-project
	$(UV_SYNC) --no-build-isolation

format-check: sync
	$(UV_RUN) python -m black --check universal_ai_config/

typecheck: sync
	$(UV_RUN) python -m mypy universal_ai_config/

shellcheck: sync
	$(UV_RUN) shellcheck install.sh uninstall.sh

test: sync
	$(UV_RUN) python -m pytest
