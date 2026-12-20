# RentEase architecture

RentEase is a student-first rental discovery application. It supports three roles: seeker, owner and administrator. The core design is a React single-page client served from the same origin as a FastAPI REST service. Persistent state lives in PostgreSQL; local development and isolated tests can use SQLite.

## System overview

```mermaid
flowchart LR
    S["Room seeker"] --> UI
    O["Property owner"] --> UI
    A["Administrator"] --> UI
    subgraph App["RentEase web service"]
        UI["React + TypeScript"]
        API["FastAPI /api/v1"]
        AUTH["JWT authentication<br/>Role + resource authorization"]
        UI -->|"HTTPS REST / private chat"| API
        API --> AUTH
        AUTH --> MOD["Discovery, listings,<br/>visits, matching, moderation"]
    end
    MOD --> DB[("PostgreSQL<br/>Records + uploaded photos")]
    UI --> MAP["OpenStreetMap tiles"]
    CI["GitHub Actions<br/>Build + API + browser tests"] -->|"Passing checks"| DEPLOY["Render container deployment"]
    DEPLOY --> App
```

## Main data relationships

```mermaid
erDiagram
    USERS ||--o{ LISTINGS : owns
    USERS ||--o{ FAVORITES : saves
    LISTINGS ||--o{ FAVORITES : saved_by
    USERS ||--o{ CONVERSATIONS : participates
    LISTINGS ||--o{ CONVERSATIONS : concerns
    CONVERSATIONS ||--o{ MESSAGES : contains
    USERS ||--o{ MESSAGES : sends
    USERS ||--o{ VISITS : participates
    LISTINGS ||--o{ VISITS : scheduled_for
    USERS ||--o{ REPORTS : submits
    LISTINGS ||--o{ REPORTS : reported
    USERS ||--o| ROOMMATE_PROFILES : opts_in
    USERS ||--o{ USER_BLOCKS : controls
    USERS ||--o{ NOTIFICATIONS : receives
    USERS {
        bigint id PK
        string name
        string email UK
        string password_hash
        string role
    }
    LISTINGS {
        bigint id PK
        bigint owner_id FK
        string title
        string city
        int rent
        int available_beds
        string availability_confirmed_at
        string status
    }
    FAVORITES {
        bigint user_id FK
        bigint listing_id FK
    }
    CONVERSATIONS {
        bigint id PK
        bigint listing_id FK
        bigint seeker_id FK
        bigint owner_id FK
    }
    MESSAGES {
        bigint id PK
        bigint conversation_id FK
        bigint sender_id FK
        string body
    }
    VISITS {
        bigint id PK
        bigint listing_id FK
        bigint seeker_id FK
        bigint owner_id FK
        string scheduled_at
        string status
    }
    REPORTS {
        bigint id PK
        bigint listing_id FK
        bigint reporter_id FK
        string status
    }
    ROOMMATE_PROFILES {
        bigint user_id PK
        string profile_id UK
        int enabled
        string city_key
        int budget_max
    }
    USER_BLOCKS {
        bigint blocker_id FK
        bigint blocked_id FK
    }
    NOTIFICATIONS {
        bigint id PK
        bigint user_id FK
        string kind
        string read_at
    }
```

This diagram shows central entities and selected fields. It omits implementation fields, image storage tables and authentication throttling tables for readability. The exact schema lives in `backend/database.py`, `backend/media.py` and `backend/rate_limit.py`.

## Key workflows and boundaries

| Workflow | Design |
|---|---|
| Discover rooms | Public active listings, search, filters, campus distance and rule-based scoring. |
| Publish listing | Authenticated owner; create/update and moderation rules enforced server-side. |
| Compare costs | Client calculation; unknown owner-provided costs stay unknown. |
| Contact owner | Seeker-to-owner conversation bound to a listing; participants only; block controls enforced on writes. |
| Visits | Role-checked status transitions; notification recorded transactionally. |
| Match roommates | Seeker-only opt-in, anonymous city/preferences; deterministic heuristic, no contact details. |
| Owner dashboard | Own listings and aggregate database counts, not revenue estimates or invented views. |
| Moderation | Administrator-only listing review, reports, suspension/restoration. |

## Engineering trade-offs

- A single service and relational database make the app easier to deploy and debug at portfolio scale.
- Same-origin hosting simplifies production API access. Local development uses a Vite API proxy.
- Existing databases gain additive tables and columns during startup; migrations do not replace existing rows.
- Image bytes are stored with a quota to preserve them across ephemeral web-service restarts. Large deployments should use object storage.
- Matching is explainable and rule-based. Distance is straight-line, not routing; availability is an owner assertion.

## Security and release boundary

The application includes hashed passwords, expiring signed access tokens, role and resource controls, auth throttling, privacy controls, moderation, uploaded-image validation and API cache protection. These controls are tested but not a professional security assessment.

Before onboarding real tenants: provide durable database backups, operational moderation, identity verification, a privacy policy and account recovery, plus external security and accessibility review. The free hosting blueprint is for a temporary portfolio demonstration, not a production rental marketplace.
