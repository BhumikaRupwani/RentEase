# RentEase demo and interview guide

## Start an isolated demo

Follow the [README quick start](../README.md) with a new local development database and demo seeding enabled. The example properties, photos, accounts, activity and messages are fictional; do not demonstrate with a live tenant account. The deployed website intentionally has no fake listings or public demo credentials.

## A two-minute walkthrough

| Time | What to show | What to explain |
|---|---|---|
| 0:00–0:20 | Explore, search and campus filters | Students can find affordable nearby rooms instead of relying on scattered listings. Distance and preferences are explainable. |
| 0:20–0:40 | Compare two rooms and cost calculator | Compare rent, deposit, amenities and freshness; estimate total monthly expenditure. |
| 0:40–1:00 | Seeker sign-in, message owner, request a visit | Messages are private to the participants. A visit can be accepted or declined. |
| 1:00–1:20 | List your property, owner dashboard and availability | New owners register and existing owners sign in; owners can add photos and manage their listings, beds, availability and visits. |
| 1:20–1:40 | Roommate preferences and notifications | Anonymous opt-in matching uses budget and lifestyle; new messages and visits produce in-app notifications. |
| 1:40–2:00 | Architecture and automated checks | FastAPI, React, PostgreSQL, role authorization and regression checks form a genuine full-stack system. |

## Screenshots

[Desktop homepage](screenshots/explore.jpg) · [Owner dashboard](screenshots/owner.jpg) · [Private messages](screenshots/messages.jpg) · [Mobile homepage](screenshots/mobile.jpg). These are screenshots of the actual local demo, with fictional accounts and listings.

## Resume description

**RentEase | Full-stack accommodation discovery platform (React, TypeScript, FastAPI, PostgreSQL)**

- Built a role-based room and PG discovery platform with listing search, campus-distance filters, private owner conversations, visit scheduling and moderation.
- Implemented explainable preference matching, room comparisons, monthly cost estimates, availability reconfirmation, anonymous roommate discovery and in-app notifications.
- Developed API and browser regression coverage using isolated fictional data and automated PostgreSQL and frontend checks through GitHub Actions.

Repository: https://github.com/BhumikaRupwani/RentEase

Live demonstration: https://rentease-bhumika.onrender.com

## Interview-ready explanations

- **Why this project?** It addresses the practical difficulty students face when finding accommodation after leaving a hostel.
- **Why PostgreSQL?** Listings, conversations, visits, favorites and notifications have well-defined relational ownership and consistency requirements.
- **How do recommendations work?** The backend computes deterministic scores from selected preferences, distance and listing information. These are explainable heuristics, not trained AI models.
- **How is privacy protected?** Authentication, resource-level access checks, account blocking and opt-in roommate discovery limit what other users can see or do.
- **What would you improve at production scale?** Durable backups, identity checks, recovery and verification, moderation operations, storage scaling, security assessment and accessibility testing.

Present only work you understand and can explain. The demonstration is a portfolio release, not an independently verified or commercially launched marketplace.
