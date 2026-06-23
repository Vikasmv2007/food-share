# Makefile for food-share

.PHONY: install playground run test

install:
	uv sync

playground:
	uv run adk web food_share --host 127.0.0.1 --port 18081 --reload_agents

run:
	uv run uvicorn food_share.fast_api_app:app --host 127.0.0.1 --port 8000

test:
	uv run pytest tests/
