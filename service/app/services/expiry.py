"""F12 – hold expiry job (every EXPIRY_INTERVAL_SECONDS, default 30 s).

HELD -> EXPIRED when hold_expires_at has passed; CONFIRMED -> COMPLETED when
end_time has passed. Each UPDATE takes row locks, so it waits for a payment or
cancel that holds the same row (SELECT ... FOR UPDATE) and then sees its result:
only one terminal transition is possible (NS-20).
"""
from __future__ import annotations

import logging
import threading

log = logging.getLogger("parking.expiry")


def run_once(conn) -> dict:
    with conn.transaction():
        expired = conn.execute(
            """UPDATE reservations SET status = 'EXPIRED', version = version + 1, updated_at = now()
                WHERE status = 'HELD' AND hold_expires_at <= now()"""
        ).rowcount
        completed = conn.execute(
            """UPDATE reservations SET status = 'COMPLETED', version = version + 1, updated_at = now()
                WHERE status = 'CONFIRMED' AND end_time <= now()"""
        ).rowcount
    return {"expired": expired, "completed": completed}


class ExpiryJob:
    def __init__(self, database, interval_seconds: int):
        self.database = database
        self.interval = interval_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self.interval <= 0:
            return
        self._thread = threading.Thread(target=self._loop, name="expiry-job", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                with self.database.connection() as conn:
                    result = run_once(conn)
                if result["expired"] or result["completed"]:
                    log.info("expiry job: %s", result)
            except Exception:  # keep running; the next round retries
                log.exception("expiry job failed")
