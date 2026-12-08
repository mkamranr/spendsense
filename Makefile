.PHONY: setup demo up down logs ps smoke smoke-ai backup bundle verify-backup maintenance update test dev-backend dev-frontend

setup:            ## Generate secrets, build and start
	./scripts/setup.sh
demo:             ## Start and load sample statements into a demo account
	./scripts/setup.sh --demo
up:
	docker compose up -d
down:
	docker compose down
logs:
	docker compose logs -f --tail=100 backend worker
ps:
	docker compose ps
smoke:            ## End-to-end check against the running instance (creates and deletes a test user)
	python3 scripts/smoke_test.py --url http://localhost:$${SPENDSENSE_PORT:-8080}
smoke-ai:         ## Same, plus AI checks against the bundled Ollama (needs: docker compose --profile ai up -d + a pulled model; MODEL=...)
	python3 scripts/smoke_test.py --url http://localhost:$${SPENDSENSE_PORT:-8080} --ai-url http://ollama:11434/v1 --ai-model $${MODEL:?set MODEL=<pulled model>}
backup:
	./scripts/backup.sh
bundle:           ## Offline installation bundle in dist/ (add ARGS="--model qwen2.5:7b" to include a model)
	./scripts/make_offline_bundle.sh $(ARGS)

verify-backup:    ## Test-restore the newest backup into a scratch database
	./scripts/backup.sh --verify "$$(ls -d backups/20* | tail -1)"

maintenance:      ## Run housekeeping once (retention, old reports, expired locked uploads)
	docker compose exec backend python -m app.maintenance

update:           ## Rebuild after pulling new code: keeps .env, adds new secrets, migrates, waits until healthy
	./scripts/setup.sh
test:             ## Backend tests (needs Postgres on localhost:5432, see README)
	cd backend && python -m pytest -q
dev-backend:
	cd backend && SPENDSENSE_PROCESS_INLINE=true uvicorn app.main:app --reload
dev-frontend:
	cd frontend && npm run dev
