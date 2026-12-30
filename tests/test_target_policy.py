import unittest

from pulsecheck.target_policy import (
    TargetPolicyError,
    build_service_target_url,
    is_allowed_service_target_url,
    is_allowed_target_url,
    normalize_origin,
    parse_allowed_origins,
    target_url_for_base_url,
)


class TargetPolicyTests(unittest.TestCase):
    def test_allowed_targets_are_normalized_and_restricted_to_origin(self) -> None:
        allowed = parse_allowed_origins(" HTTPS://Perf.Example.Internal:443/ ")

        self.assertIn("https://perf.example.internal:443", allowed)
        self.assertTrue(
            is_allowed_target_url(
                "https://perf.example.internal/health",
                allowed,
            )
        )
        self.assertFalse(
            is_allowed_target_url(
                "https://other.example.internal/health",
                allowed,
            )
        )
        self.assertFalse(
            is_allowed_target_url(
                "https://perf.example.internal/admin",
                allowed,
            )
        )

    def test_profile_target_uses_only_health_path(self) -> None:
        self.assertEqual(
            target_url_for_base_url("https://perf.example.internal:8443"),
            "https://perf.example.internal:8443/health",
        )

    def test_origin_rejects_paths_credentials_and_invalid_hostnames(self) -> None:
        for value in (
            "https://perf.example.internal/health",
            "https://user:password@perf.example.internal",
            "https://bad host.example",
            "https://\ud800.example",
        ):
            with self.subTest(value=value):
                with self.assertRaises(TargetPolicyError):
                    normalize_origin(value)

    def test_service_endpoint_urls_stay_on_the_allow_listed_origin(self) -> None:
        allowed = ("https://perf.example.internal:443",)
        target = build_service_target_url(
            "https://perf.example.internal/api",
            "/v1/items",
        )
        self.assertEqual(target, "https://perf.example.internal/api/v1/items")
        self.assertTrue(is_allowed_service_target_url(target, allowed))
        for path in ("/../admin", "/%2e%2e/admin", "/items?next=other", "/items&x=y"):
            with self.subTest(path=path):
                with self.assertRaises(TargetPolicyError):
                    build_service_target_url(
                        "https://perf.example.internal",
                        path,
                    )


if __name__ == "__main__":
    unittest.main()
