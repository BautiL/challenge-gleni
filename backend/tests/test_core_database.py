"""Database URL normalization tests."""

from __future__ import annotations

import unittest

from app.core.database import _build_database_url


class DatabaseUrlTests(unittest.TestCase):
    def test_normalizes_plain_postgresql_url(self) -> None:
        url = _build_database_url("postgresql://user:pass@host:6543/db")

        self.assertTrue(url.startswith("postgresql+asyncpg://"))
        self.assertIn("prepared_statement_cache_size=0", url)

    def test_normalizes_postgres_scheme(self) -> None:
        url = _build_database_url("postgres://user:pass@host:6543/db")

        self.assertTrue(url.startswith("postgresql+asyncpg://"))

    def test_keeps_non_postgres_urls_untouched(self) -> None:
        self.assertEqual(
            _build_database_url("sqlite+aiosqlite:///test.db"),
            "sqlite+aiosqlite:///test.db",
        )

    def test_does_not_duplicate_the_cache_parameter(self) -> None:
        url = "postgresql+asyncpg://host/db?prepared_statement_cache_size=0"

        self.assertEqual(_build_database_url(url), url)


if __name__ == "__main__":
    unittest.main()
