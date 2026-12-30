import asyncio
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from pulsecheck.config import Settings
from pulsecheck.web import _lock_sqlite_writes, create_app


class DatabaseUpgradeTests(unittest.IsolatedAsyncioTestCase):
    async def test_sqlite_write_lock_serializes_profile_and_run_transactions(self) -> None:
        with TemporaryDirectory() as temp_dir:
            url = URL.create("sqlite+aiosqlite", database=str(Path(temp_dir) / "lock.db"))
            engine = create_async_engine(url)
            sessions = async_sessionmaker(engine)
            waiting = asyncio.Event()

            async def second_writer() -> int:
                async with sessions() as session:
                    async with session.begin():
                        waiting.set()
                        await _lock_sqlite_writes(session)
                        return await session.scalar(text("SELECT value FROM example"))

            try:
                async with engine.begin() as connection:
                    await connection.execute(text("CREATE TABLE example (value INTEGER)"))
                    await connection.execute(text("INSERT INTO example VALUES (1)"))
                async with sessions() as session:
                    async with session.begin():
                        await _lock_sqlite_writes(session)
                        await session.execute(text("UPDATE example SET value = 2"))
                        task = asyncio.create_task(second_writer())
                        await waiting.wait()
                        await asyncio.sleep(0.1)
                        self.assertFalse(task.done())
                self.assertEqual(await asyncio.wait_for(task, timeout=5), 2)
            finally:
                await engine.dispose()

    async def test_sqlite_startup_adds_run_target_columns_to_existing_database(self) -> None:
        with TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "legacy.db"
            connection = sqlite3.connect(database_path)
            try:
                connection.execute(
                    """
                    CREATE TABLE runs (
                        id VARCHAR(36) PRIMARY KEY,
                        tool VARCHAR(16) NOT NULL,
                        scenario_id VARCHAR(64) NOT NULL,
                        status VARCHAR(16) NOT NULL,
                        virtual_users INTEGER NOT NULL,
                        duration_seconds INTEGER NOT NULL,
                        created_at DATETIME NOT NULL,
                        started_at DATETIME,
                        completed_at DATETIME,
                        metrics JSON,
                        error_message TEXT,
                        CONSTRAINT ck_runs_vus CHECK (virtual_users BETWEEN 1 AND 3),
                        CONSTRAINT ck_runs_duration CHECK (duration_seconds BETWEEN 1 AND 30)
                    )
                    """
                )
                connection.execute(
                    """
                    CREATE TABLE oauth_profiles (
                        id VARCHAR(36) PRIMARY KEY,
                        name VARCHAR(80) NOT NULL,
                        name_key VARCHAR(240) NOT NULL,
                        token_url VARCHAR(2048) NOT NULL,
                        client_auth_method VARCHAR(8) NOT NULL,
                        scopes TEXT NOT NULL,
                        credentials_encrypted TEXT NOT NULL
                    )
                    """
                )
                connection.execute(
                    """
                    INSERT INTO oauth_profiles
                    VALUES ('legacy-oauth', 'Legacy', 'legacy', 'https://example.invalid/token',
                            'basic', '', 'legacy-encrypted')
                    """
                )
                connection.execute(
                    """
                    INSERT INTO runs (
                        id, tool, scenario_id, status, virtual_users,
                        duration_seconds, created_at
                    ) VALUES (
                        'legacy-run', 'k6', 'local-health-check', 'COMPLETED',
                        1, 5, '2025-01-01 00:00:00'
                    )
                    """
                )
                connection.commit()
            finally:
                connection.close()

            settings = Settings(
                database_url=URL.create(
                    "sqlite+aiosqlite",
                    database=str(database_path),
                ).render_as_string(hide_password=False),
            )
            app = create_app(settings, create_schema=True)
            async with app.router.lifespan_context(app):
                async with AsyncClient(
                    transport=ASGITransport(app=app),
                    base_url="http://127.0.0.1",
                ) as client:
                    response = await client.get("/api/v1/runs")
                    profiles = await client.get("/api/v1/oauth-profiles")

            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(profiles.status_code, 200, profiles.text)
            self.assertEqual(profiles.json()["profiles"][0]["grant_type"], "password")
            legacy_run = response.json()["runs"][0]
            self.assertEqual(legacy_run["environment_name"], "Local machine")
            self.assertEqual(
                legacy_run["target_url"],
                "http://127.0.0.1:8080/health",
            )
            self.assertIsNone(legacy_run["environment_id"])
            self.assertIsNone(legacy_run["thresholds"])

            connection = sqlite3.connect(database_path)
            try:
                table = connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
                    ("scenario_definitions",),
                ).fetchone()
                self.assertIsNotNone(table)
                with self.assertRaises(sqlite3.IntegrityError):
                    connection.execute(
                        "UPDATE runs SET virtual_users = 51 WHERE id = 'legacy-run'"
                    )
            finally:
                connection.close()


if __name__ == "__main__":
    unittest.main()
