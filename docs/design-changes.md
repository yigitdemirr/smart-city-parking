# Design changes since M1

The lab brief asks to record every change to the M1 design. Add one row per change.

| Date | Revision (commit) | Area | Change | Reason |
|---|---|---|---|---|
| – | `m1` | – | Baseline design (report M1) | – |
| 2026-12-02 | `m2` | Database | New operation type `ADMIN_CREATE_FACILITY` (migration `002`) | Creating a facility is an idempotent admin request; M1 listed only `ADMIN_UPSERT_SPACE` |
| 2026-12-02 | `m2` | API | New `GET /admin/facilities` (all facilities with spaces, also inactive, with `version`) and `GET /auth/me` | The admin screen needs the current `version` for optimistic locking |
| 2026-12-02 | `m2` | API | Responses carry extra fields: reservation `facilityName`, `facilityAddress`, `pricePerHour`, `version`; search `query.positionAgeS`, result `withinAccuracy` | Client shows the uncertainty circle ("about here") and position age without extra requests |
| 2026-12-02 | `m2` | Service | The operations row is inserted first, the business change runs in a SAVEPOINT; validation of the hold period happens inside the operation | Concurrent duplicates wait on the primary key before doing work; an old operationId is replayed instead of re-validated |
| 2026-12-02 | `m2` | Service | A simulated decline (402), and HOLD_EXPIRED/expired-cancel (409) commit their state change and are stored as outcome `REJECTED` | The DECLINED payment row and the EXPIRED status are real changes (NS-16, NS-17) |
| 2026-12-02 | `m2` | Client | Pending operations and read cache kept in memory; SQLite cache and persistent pending store moved to M3 | Scope of M2; recovery within one app session already works |
| 2026-12-02 | `m2` | Client | Demo positions (fixed points in Łódź) as a test substitute for GPS | Repeatable demo; usable when location is unavailable (Lab 08) |
| 2026-12-02 | `m2` | Client | Logout = the app forgets the JWT (no server endpoint) | Stateless JWT from M1 |

