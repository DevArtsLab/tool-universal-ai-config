.PHONY: check format-check typecheck test

check: format-check typecheck test

format-check:
	python -m black --check universal_ai_config/

typecheck:
	python -m mypy universal_ai_config/

test:
	python -m pytest
