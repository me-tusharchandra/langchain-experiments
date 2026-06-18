# Convenience commands. Run `make` or `make help` to list.
# The agent needs NO Docker — only the optional Langfuse tracing UI does.

COMPOSE = docker compose --env-file docker/langfuse/.env -f docker/langfuse/docker-compose.yml

.DEFAULT_GOAL := help

help: ## list targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/' | sort | column -t -s "$$(printf '\t')"

setup: ## first-time setup: create .env files from the templates
	@[ -f .env ] || cp .env.example .env
	@[ -f docker/langfuse/.env ] || cp docker/langfuse/.env.example docker/langfuse/.env
	@echo "✓ .env files ready. Put your OpenAI key in .env, then: make check && make chat"

check: ## preflight: OpenAI key / DB / write-guard / (optional) Langfuse
	uv run python check.py

chat: ## start the interactive analyst agent (no Docker needed)
	uv run python chat.py

# ---- optional: self-hosted Langfuse observability (Docker) ----
langfuse-up: ## start Langfuse tracing UI at http://localhost:3060
	$(COMPOSE) up -d

langfuse-down: ## stop Langfuse (keeps trace data)
	$(COMPOSE) down

langfuse-ps: ## Langfuse container status
	$(COMPOSE) ps

langfuse-logs: ## follow Langfuse web logs
	$(COMPOSE) logs -f langfuse-web

langfuse-nuke: ## stop Langfuse AND delete all its data
	$(COMPOSE) down -v
