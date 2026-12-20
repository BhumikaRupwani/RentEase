# RentEase

**Find your space. Live with ease.**

A student-first accommodation discovery and rental management platform, built from the practical challenge of finding affordable rooms and PGs near college.

RentEase brings room seekers and property owners together through searchable listings, room photos, location information, private messages and visit requests. This is an independent project for Bhumika.

## Stack

- React + TypeScript + Vite, responsive forest-green and warm-ivory interface
- FastAPI REST API with JWT authentication and server-side role checks
- PostgreSQL for persistent relational data; SQLite fallback for local development
- Leaflet and OpenStreetMap for listing locations
- Local image uploads for the MVP; use durable storage for a public deployment
- Docker Compose, GitHub Actions build and test workflow

## Quick start (development)

Requirements: Python 3.12+, Node.js 24+, npm.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cd frontend && npm ci && cd ..
./scripts/dev.sh
```

Open the URL printed by Vite (typically http://localhost:5173). FastAPI API docs are at http://localhost:8000/docs.

On Windows, open separate terminals:

```powershell
python -m uvicorn backend.main:app --reload --port 8000
```

```powershell
cd frontend
npm run dev
```

## Run with PostgreSQL and Docker

Requires Docker with Compose v2. Set a random secret in a local `.env` file (never commit the file):

```bash
printf 'JWT_SECRET=%s\n' "$(openssl rand -hex 32)" > .env
docker compose up --build
```

Open http://localhost:8000. Both the database and uploaded photos have persistent Docker volumes. This Compose configuration is for a local demonstration, not an internet-facing production configuration.

## Demo accounts

The development build uses explicitly fictional sample Nagpur listings and illustrative AI-generated room photos. These are not actual available properties.

| Role | Email | Password |
| --- | --- | --- |
| Room seeker | student@example.com | DemoPass123! |
| Property owner | owner@example.com | DemoPass123! |

Disable the seed (`DEMO_SEED=false`) for a new real database. For production, do not reuse the demo database, demo users, or credentials.

## Project structure

```
frontend/       React UI and demo image assets
backend/        FastAPI API, data and auth layer, API tests
deploy/         Same-origin production application entry point
scripts/        Local development helpers
.github/        CI workflow
Dockerfile      Multi-stage production container
compose.yaml    Local web application + PostgreSQL
```

## Administrator setup

The API includes role-protected moderation endpoints. Create an administrator interactively with `python -m backend.create_admin` against the intended database; no administrator credentials are preconfigured. A full web moderation dashboard is not yet included.

## Test

```bash
pip install -r backend/requirements.txt pytest httpx
python -m pytest backend/tests -q
cd frontend && npm ci && npm run build
```

Browser smoke test (requires an isolated seeded server): install `playwright`, run `python -m playwright install chromium` and execute `python tests/browser_smoke.py` from the repository root. Do not run it against real property or user data.

## Deployment

The container serves the compiled frontend and REST API from one origin (the app entry point is `deploy.main:app`). Configure `DATABASE_URL`, a unique `JWT_SECRET`, `ENVIRONMENT=production`, `DEMO_SEED=false` and a persistent `UPLOAD_DIR`. Use a managed PostgreSQL database or self-hosted PostgreSQL with private networking, TLS for public traffic and durable media storage. Never commit connection credentials.

A public deployment has not been authorized against a verified Bhumika-owned account. The source and configuration can be uploaded to her own repository after verifying ownership.

## Product scope

MVP: registration/login, owner and seeker workflows, listing management, multiple photos, search and filtering, maps, saved rooms, private conversations, visit requests and vacancy management.

Before a genuine public launch: verified owner identity, administrator interface and operational moderation workflows; report review and blocking controls; stronger rate limiting and abuse prevention; privacy policy and consent; password reset/email verification; backup and monitoring; stable media hosting; accessibility and security review. AI recommendations, roommate matching, advanced search, college-distance calculations and notifications should be implemented against real requirements and legitimate data.

No real properties, tenants, reviews or verification claims are implied by the sample data.
