# RentEase

**Find your space. Live with ease.**

A student-first accommodation discovery and rental management platform, built from the practical challenge of finding affordable rooms and PGs near college.

RentEase brings room seekers and property owners together through searchable listings, room photos, location information, private messages and visit requests. This is an independent project for Bhumika.

## Stack

- React + TypeScript + Vite, responsive forest-green and warm-ivory interface
- FastAPI REST API with JWT authentication and server-side role checks
- PostgreSQL for persistent relational data; SQLite fallback for local development
- Leaflet and OpenStreetMap for listing locations
- PostgreSQL-backed photo storage with a configurable quota; object storage is recommended for larger installations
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

Open http://localhost:8000. Database records and newly uploaded photos persist in the PostgreSQL volume. This Compose configuration is for a local demonstration, not an internet-facing production configuration.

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

The API includes role-protected moderation endpoints. Create an administrator interactively with `python -m backend.create_admin` against the intended database; no administrator credentials are preconfigured. Sign in with the administrator account to open the dashboard. Review user reports, mark reports resolved or dismissed, and suspend or restore a listing. Demonstration listings cannot be marked verified. Verification is only an administrative flag, not an automatic identity or safety guarantee.

For hosts without interactive shell access, securely set `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` (minimum 12 characters), optionally `BOOTSTRAP_ADMIN_NAME`, before startup. The startup process creates a new admin only and never elevates existing accounts or resets passwords. Remove the bootstrap values from the host environment once the administrator exists.

## Campus-based discovery and smart matching

The college-search feature ranks and filters listings using estimated straight-line distance from a campus reference point. VNIT and RTMNU reference points are approximate campus-area centers derived from public OpenStreetMap data ([VNIT way 27054439](https://www.openstreetmap.org/way/27054439), [RTMNU way 27060028](https://www.openstreetmap.org/way/27060028)); they do not imply institution endorsement. Map data © OpenStreetMap contributors. Demo campuses and properties are clearly marked and only seeded in development. Configure additional legitimate campus locations through `CAMPUSES_JSON` using a JSON array of objects with `id`, `name`, `city`, `latitude`, and `longitude`. Do not invent coordinates.

Smart matches use explainable, deterministic preferences (budget, amenities, distance and update freshness); the score is a heuristic, not a trained ML model or a guarantee of suitability. Actual commute routes and travel times are not calculated.

## V0.3: comparison, cost estimates, availability and safety

Compare rooms side by side by rent, deposit, amenities, location and availability. The calculator separates recurring monthly expenses from the one-time deposit and allows the seeker to enter their own travel and living-cost estimates. Owner-provided costs are optional: unknown costs are not included as confirmed charges. Estimates are not bills or payment commitments.

Owners can explicitly reconfirm availability; creating a listing or changing its vacancy count also records a confirmation. Recent confirmation means within seven days; older or unconfirmed listings should be checked with the owner. A confirmation is a timestamped owner statement, not a guarantee of vacancy or an independent safety verification.

Users can block and unblock contacts; blocking prevents new direct messages and visit requests between the two accounts in either direction while retaining existing conversation history. Blocking also cancels pending or accepted visits between the two accounts; unblocking does not restore cancelled visits. Listing reports and administrative moderation remain available. Always arrange a safe in-person viewing, verify the property and owner independently, and avoid paying before checking the accommodation. Do not disclose sensitive personal or financial information through chat.

## V0.4: roommate discovery, owner insights and notifications

Seeker accounts can opt in to anonymous roommate discovery, using a preferred city, budget and lifestyle preferences. Matching is a deterministic compatibility heuristic, not AI, a background check, or a recommendation about personal safety. Profiles are hidden by default and can be opted out of. No names, emails, phone numbers, exact addresses or public contact links are displayed; roommate-to-roommate messaging is not part of this release. Owners cannot browse seeker roommate profiles.

The owner analytics view shows aggregate activity on an owner's own listings, including saves, conversations and visit requests by status. These are actual application records, not page-view tracking, revenue estimates or fabricated analytics.

In-app notifications cover new messages and visit activity. They are account-private, persist in the database, and can be marked read. There are no SMS, email or paid push services. Notifications begin with new events after the upgrade; older history remains accessible through messages and visits.

The same-origin deployment adds security headers and prevents shared caching of API responses. These are useful baseline protections but do not constitute a formal penetration test.

## Test

```bash
pip install -r backend/requirements.txt pytest httpx
python -m pytest backend/tests -q
cd frontend && npm ci && npm run build
```

Browser smoke test (requires an isolated seeded server): install `playwright`, run `python -m playwright install chromium` and execute `./scripts/browser-tests.sh` from the repository root after building the frontend. The script launches fresh demo servers and exercises V0.1, V0.2, V0.3 and V0.4 journeys. Do not run it against real property or user data.

## Deployment

The container serves the compiled frontend and REST API from one origin (the app entry point is `deploy.main:app`). Configure `DATABASE_URL`, a unique `JWT_SECRET`, `ENVIRONMENT=production`, `DEMO_SEED=false`. Production requires PostgreSQL. New image bytes persist in the database rather than the web service filesystem; an optional `MEDIA_QUOTA_BYTES` cap defaults to 200 MiB. Use private networking, TLS for public traffic, backups and object storage as the product grows. Never commit connection credentials.

The [Render Blueprint](render.yaml) specifies a **temporary free portfolio deployment**, including a Singapore-region web service and PostgreSQL database, a platform-generated JWT secret and automated deploys after passing checks. A Render Free Postgres database expires after 30 days and has no managed backups; a free web service spins down after inactivity. Review [Render's free plan limits](https://render.com/docs/free) before applying. Do not use the temporary database for real tenant information; arrange a durable PostgreSQL service and backups before its expiration. The app runs with DEMO_SEED=false in production and starts with no demo users or fake available rooms.

To deploy: open [Render Blueprint setup](https://dashboard.render.com/blueprint/new?repo=https://github.com/BhumikaRupwani/RentEase) from the owner’s Render account, review both compute plans (Free), and apply. Review the health endpoint `/api/v1/health` after deployment. Do not apply against an unrelated workspace. For longer-term hosting, use managed external PostgreSQL and set `DATABASE_URL` securely, rather than creating Render's expiring database. No cloud resources are created by this repository alone.

## Product scope

MVP: registration/login, owner and seeker workflows, listing management, multiple photos, search and filtering, maps, saved rooms, private conversations, visit requests and vacancy management.

V0.2 adds campus radius/distance search, explainable recommendation scores, admin reporting/moderation, map-picked listing locations, database-backed photos, and fixed-window authentication throttling. V0.3 adds room comparison, a monthly and move-in budget calculator, confirmed availability, optional owner-provided recurring expenses, and contact blocking. Before a genuine public launch: verified owner identity and operational moderation; stronger abuse prevention; privacy policy and consent; password reset/email verification; backup and monitoring; object storage for scale; accessibility and security review. V0.4 adds anonymous, opt-in roommate discovery, owner-only analytics and private database-backed notifications. Roommate-to-roommate contact and external notification channels remain future work.

No real properties, tenants, reviews or verification claims are implied by the sample data.
