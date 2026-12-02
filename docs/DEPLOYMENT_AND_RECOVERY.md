# STARK INTERFACE — Deployment, Staging, HTTPS & Backup Runbook

## 1. Environments (Development, Staging, Production)

- **Development**: `docker compose up -d --build` using `.env` (`ENVIRONMENT=development`, `COOKIE_SECURE=false`).
- **Staging / Production**: Use `docker-compose.prod.yml` with an external untracked env file (`.env.production`):
  ```bash
  docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build
  ```
- **Required Variables**: `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `DATABASE_URL`, `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `CORS_ORIGINS`, `NEXT_PUBLIC_API_URL`, `COOKIE_SECURE=true` (behind HTTPS).
- **Optional External Services**: `OPENAI_API_KEY` / `GROQ_API_KEY` / `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` / `OLLAMA_BASE_URL` for external LLMs (otherwise built-in deterministic planner runs offline), and CUDA GPU node + `AI_RECON_ENDPOINT` for GPU dense stereo / neural depth reconstruction.

## 2. Database Migrations (Zero Data Loss)

Before deploying new containers, apply incremental Alembic migrations cleanly:
```bash
docker exec stark_api sh -c "cd /app/apps/api && alembic upgrade head"
```
All project IDs, scenes, uploaded assets, personal templates, and version snapshots are preserved non-destructively across upgrades.

## 3. Reverse Proxy & HTTPS

`infrastructure/nginx/stark.conf` forwards `/api/` with `proxy_buffering off` (required for SSE reconstruction telemetry) and `client_max_body_size 64M` (for multi-image capture uploads and 3D `.glb`/`.starkproj` imports), and proxies `/` to Next.js. Mount Let's Encrypt / TLS certificates into `/etc/nginx/certs` and uncomment the HTTPS `443` server block + HSTS header before public internet exposure.

## 4. Backup & Verified Restore Schedule

Schedule daily cron backups (`0 2 * * *`):
```bash
chmod +x scripts/backup.sh scripts/restore.sh
./scripts/backup.sh /var/backups/stark
```
To restore from a verified timestamped snapshot:
```bash
./scripts/restore.sh /var/backups/stark/stark_backup_<TIMESTAMP>
```
Both `pg_dump --format=custom` and `storage_data.tar.gz` are verified with `SHA256SUMS` prior to restoration.
