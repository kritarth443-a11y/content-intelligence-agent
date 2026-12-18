# Cloud Development Setup (GitHub Codespaces)

Run the full Docker Compose stack (`postgres`, `redis`, `api`, `worker`, `web`) in GitHub Codespaces without consuming local laptop disk space.

---

## 1. Launch a Codespace
1. Open the private repository on GitHub (`kritarth443-a11y/content-intelligence-agent`).
2. Click **Code → Codespaces → Create codespace on `main`** (or click the **...** menu → **New with options...**).
3. Select a **2-core** machine (`4 GB` or `8 GB` RAM) to conserve the **120 core-hours/month** GitHub Free quota.
4. Set **Idle timeout** in GitHub Settings → Codespaces to **15 minutes** (or stop the Codespace manually when done) so unused containers do not burn core-hours.

The devcontainer (`.devcontainer/devcontainer.json`) installs **Docker-in-Docker** (`docker compose` v2) and **Node.js LTS**, forwards ports `3000`, `8000`, `5432`, and `6379`, and initializes `.env` from `.env.example` if missing—without auto-starting `docker compose up` on boot.

---

## 2. Run Phase 1.1 + Phase 2 Full-Stack Verification
Inside the Codespaces terminal:

```bash
# 1. Validate Compose config & build images
docker compose config
docker compose build

# 2. Start PostgreSQL and Redis first and confirm healthy
docker compose up -d postgres redis
docker compose ps

# 3. Start API and Worker, then run Alembic & backend/worker pytest
docker compose up -d api worker
docker compose exec api alembic upgrade head
docker compose exec api alembic current
docker compose exec api pytest -v
docker compose exec worker pytest -v

# 4. Probe live health endpoints
curl -i http://localhost:8000/api/v1/health/live
curl -i http://localhost:8000/api/v1/health/ready

# 5. Start Web and verify frontend checks
docker compose up -d web
docker compose exec web npx tsc --noEmit
docker compose exec web npm run lint
docker compose exec web npx vitest run
```

### Codespaces Browser Port Forwarding & CORS Note
- If accessing the web UI through VS Code desktop / local port-forwarding (`http://localhost:3000`), default `.env` values (`NEXT_PUBLIC_API_BASE_URL=http://localhost:8000` and `CORS_ORIGINS=["http://localhost:3000"]`) work as-is.
- If opening the Codespaces web URL (`https://<codespace>-3000.app.github.dev`), update `.env` in the Codespace with the forwarded `8000` URL (`NEXT_PUBLIC_API_BASE_URL=https://<codespace>-8000.app.github.dev`) and add the `3000` URL to `CORS_ORIGINS`, then set port `8000` visibility to **Public** (or matching org/private rules) and restart `api` + `web`.

---

## 3. Storage Strategy for Phase 3+ Videos
- GitHub Codespaces free storage is limited (~`15 GB` storage quota / disk). Do **not** store large test or creator videos inside the Codespace filesystem long-term.
- Starting in Phase 3+, configure `StorageBackend` toward **Cloudflare R2** (**10 GB/month** free tier, zero egress fees) rather than filling the Codespace disk.
- Periodically prune unused Docker build cache inside Codespaces (`docker system df` / `docker builder prune`) if space gets tight, and always **Stop** the Codespace when finished.
