"""Migration đợt 3–6 chỉ bổ sung; giữ xác thực và lịch sử backup/restore."""

import time

from sqlalchemy import inspect, text

from .models import (
    AIAnalysis,
    AIState,
    BackupJob,
    ManagementJob,
    RestoreJob,
    SchemaMigration,
    WorkerState,
)

VERSION = 6


def migrate(database):
    database.require_initialized()
    with database.engine.begin() as connection:
        # DDL và dấu phiên bản nằm cùng transaction SQLite (autocommit=False).
        SchemaMigration.__table__.create(connection, checkfirst=True)
        connection.execute(
            text("INSERT OR IGNORE INTO schema_migrations VALUES (2, :now)"),
            {"now": int(time.time())},
        )
        for table in (WorkerState.__table__, BackupJob.__table__):
            table.create(connection, checkfirst=True)
        connection.execute(
            text("INSERT OR IGNORE INTO worker_state (id,revision,phase) VALUES (1,0,'stopped')")
        )
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS job_idempotency "
                "ON backup_jobs(requester,operation,idempotency_key)"
            )
        )
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS job_active_scope "
                "ON backup_jobs(scope_key) WHERE state IN ('queued','running')"
            )
        )
        connection.execute(
            text("INSERT OR IGNORE INTO schema_migrations VALUES (3,:now)"),
            {"now": int(time.time())},
        )
        RestoreJob.__table__.create(connection, checkfirst=True)
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS restore_idempotency "
                "ON restore_jobs(requester,operation,idempotency_key)"
            )
        )
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS restore_active_scope "
                "ON restore_jobs(scope_key) WHERE state IN ('queued','running')"
            )
        )
        connection.execute(
            text("INSERT OR IGNORE INTO schema_migrations VALUES (4,:now)"),
            {"now": int(time.time())},
        )
        ManagementJob.__table__.create(connection, checkfirst=True)
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS management_idempotency "
                "ON management_jobs(requester,operation,idempotency_key)"
            )
        )
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS management_active_scope "
                "ON management_jobs(scope_key) WHERE state IN ('queued','running')"
            )
        )
        connection.execute(
            text("INSERT OR IGNORE INTO schema_migrations VALUES (5,:now)"),
            {"now": int(time.time())},
        )
        AIState.__table__.create(connection, checkfirst=True)
        AIAnalysis.__table__.create(connection, checkfirst=True)
        connection.execute(text("INSERT OR IGNORE INTO ai_state VALUES (1,0)"))
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ai_request_key "
                "ON ai_analyses(requester,idempotency_key)"
            )
        )
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ai_confirmed_attempt "
                "ON ai_analyses(job_id,fingerprint)"
            )
        )
        connection.execute(
            text("INSERT OR IGNORE INTO schema_migrations VALUES (:v,:now)"),
            {"v": VERSION, "now": int(time.time())},
        )


def ready(database):
    with database.engine.connect() as connection:
        if "schema_migrations" not in inspect(connection).get_table_names():
            return False
        return (
            connection.execute(
                text("SELECT 1 FROM schema_migrations WHERE version=:v"), {"v": VERSION}
            ).first()
            is not None
        )
