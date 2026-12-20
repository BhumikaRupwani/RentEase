# V1.0 release checklist

## Portfolio release acceptance criteria

- Build React TypeScript using the lockfile and production bundler.
- Run the complete API suite on an isolated SQLite database and PostgreSQL.
- Run all browser smoke suites (including phone-size viewport checks).
- Verify user-role boundaries, conversation/visit privacy, blocking, availability, notification ownership, and roommate opt-in.
- Verify fresh schema and additive migrations preserve existing records.
- Ensure public deployment health works and demo seeding is disabled.
- Publish checked source to the verified project owner repository.
- Verify both property entry buttons, owner registration and sign-in, listing creation, account switching and mobile navigation.
- Verify photo count, supported format and size validation; invalid selections must not trigger uploads. Test successful photo upload and listing save.
- Verify homepage cache revalidation and private API no-store headers.
- Confirm CI and deployment state separately; a GitHub push alone is not a live deployment. On the live site, only test public/read-only interactions unless an authorized test account is available.
- Capture portfolio screenshots only against a disposable fictional demo database.

## Operational limitations

- Temporary free hosting: cold starts and database expiration; do not store real tenant information.
- No paid SMS, email, payment or mapping services.
- Roommate matching is anonymous discovery; direct roommate contact is future work.
- Property availability and verification flags do not certify safety.
- Not a formal security assessment; account recovery, email verification, backups, operational moderation, privacy policy, and an accessibility audit remain prerequisites for a real public launch.
