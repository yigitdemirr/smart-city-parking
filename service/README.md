# Web service (Python 3.12 + FastAPI + PostgreSQL 16)

Implements the M1 contract [`../api/openapi.yaml`](../api/openapi.yaml) under `/api/v1`.

| Module | Role |
|---|---|
| `app/routers/*` | HTTP layer (FastAPI): validation, auth dependencies, `Idempotency-Key` |
| `app/services/operations.py` | OperationService – one DB transaction per operationId, stored response, replay, `GET /operations/{id}` |
| `app/services/search.py` | location-dependent query (haversine, radius, uncertainty circle), spaces with availability |
| `app/services/reservations.py` | hold, simulated payment, cancel, history, lazy expiry |
| `app/services/expiry.py` | expiry job every 30 s (HELD→EXPIRED, CONFIRMED→COMPLETED) |
| `app/services/admin.py` | facilities and spaces, optimistic locking (`version`) |
| `app/security.py` | bcrypt passwords, JWT (1 h) |

## Run locally

```bash
docker compose up -d db                     # from the repository root (schema + migration + seed)
cd service
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                        # set JWT_SECRET
python -m app.cli set-password admin@parking.local    # seed users have placeholder hashes
python -m app.cli set-password driver@parking.local
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Interactive docs: http://localhost:8000/api/v1/docs · health: http://localhost:8000/api/v1/health

Everything in Docker instead: `docker compose up -d --build` (then the two `set-password` commands with
`docker compose exec service python -m app.cli set-password ...`).

An existing M1 database needs the migration: `psql -d parking -f ../database/migrations/002_m2_admin_facility_operation.sql`.

## Tests

```bash
docker compose exec db createdb -U parking parking_test      # once
pytest -q          # uses TEST_DATABASE_URL; the test DB is rebuilt for every test
```

`tests/test_services.py` – service + database (holds, competing holds in parallel threads, duplicate
operationIds, lost-response recovery, payments, cancel, expiry, admin, search);
`tests/test_api.py` – HTTP level (status codes, error format, `Idempotent-Replay`, 401/403);
`tests/test_pure.py` – distance model, period rules, request models.
