-- M2 migration (see docs/design-changes.md, row 2).
-- Creating a facility is a data-changing admin request with an Idempotency-Key,
-- so it needs its own operation type. M1 only listed ADMIN_UPSERT_SPACE.
ALTER TABLE operations DROP CONSTRAINT IF EXISTS operations_operation_type_check;
ALTER TABLE operations ADD CONSTRAINT operations_operation_type_check
    CHECK (operation_type IN ('HOLD_SPACE', 'PAY_RESERVATION', 'CANCEL_RESERVATION',
                              'ADMIN_UPSERT_SPACE', 'ADMIN_CREATE_FACILITY'));
