"""Application settings tests."""

from __future__ import annotations

import unittest

from app.core.config import Settings


class CorsSettingsTests(unittest.TestCase):
    def test_accepts_json_origin_list(self) -> None:
        settings = Settings(
            _env_file=None,
            CORS_ALLOW_ORIGINS='["https://app.example.com"]',
        )

        self.assertEqual(settings.cors_allow_origins, ["https://app.example.com"])

    def test_accepts_comma_separated_origins(self) -> None:
        settings = Settings(
            _env_file=None,
            CORS_ALLOW_ORIGINS="https://app.example.com, https://admin.example.com",
        )

        self.assertEqual(
            settings.cors_allow_origins,
            ["https://app.example.com", "https://admin.example.com"],
        )


if __name__ == "__main__":
    unittest.main()
