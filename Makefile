.PHONY: index review eval serve test

index:
	uv run repoguard index --repo ./demo_repo

review:
	uv run repoguard review --repo ./demo_repo --base main --head feat/refund-refactor

eval:
	uv run repoguard eval

serve:
	uv run repoguard serve

test:
	uv run pytest -q --cov=src/repoguard --cov-report=term-missing
