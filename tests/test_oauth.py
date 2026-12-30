import os
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs

from cryptography.fernet import Fernet

from pulsecheck.credential_vault import encrypt_credentials
from pulsecheck.oauth import OAuthTokenError, acquire_oauth_token, acquire_password_grant_token


class _TokenResponse:
    def __init__(self, content: bytes) -> None:
        self.content = content

    def __enter__(self) -> "_TokenResponse":
        return self

    def __exit__(
        self,
        exception_type: object,
        exception_value: object,
        traceback: object,
    ) -> None:
        del exception_type, exception_value, traceback
        return None

    def read(self, size: int = -1) -> bytes:
        return self.content[:size]


class OAuthTests(unittest.TestCase):
    def test_client_credentials_grant_sends_no_user_password(self) -> None:
        with patch.dict(os.environ, {"PULSECHECK_SECRET_KEY": Fernet.generate_key().decode("ascii")}):
            encrypted = encrypt_credentials({"client_id": "client", "client_secret": "secret"})
            with patch("pulsecheck.oauth.build_opener") as build_opener:
                opener = build_opener.return_value
                opener.open.return_value = _TokenResponse(b'{"access_token":"token","token_type":"Bearer"}')
                token = acquire_oauth_token(
                    "https://identity.example.internal/oauth/token", "post", "read",
                    encrypted, ("https://identity.example.internal:443",), "client_credentials",
                )
        self.assertEqual(token, "token")
        request = opener.open.call_args.args[0]
        self.assertEqual(parse_qs(request.data.decode()), {
            "grant_type": ["client_credentials"], "client_id": ["client"],
            "client_secret": ["secret"], "scope": ["read"],
        })

    def test_password_grant_sends_encrypted_profile_values_and_returns_token(self) -> None:
        credentials = {
            "client_id": "client",
            "client_secret": "secret",
            "username": "user",
            "password": "password",
        }
        with patch.dict(
            os.environ,
            {"PULSECHECK_SECRET_KEY": Fernet.generate_key().decode("ascii")},
        ):
            encrypted = encrypt_credentials(credentials)
            with patch("pulsecheck.oauth.build_opener") as build_opener:
                opener = build_opener.return_value
                opener.open.return_value = _TokenResponse(
                    b'{"access_token":"temporary-token","token_type":"Bearer"}'
                )
                token = acquire_password_grant_token(
                    "https://identity.example.internal/oauth/token",
                    "basic",
                    "service.read",
                    encrypted,
                    ("https://identity.example.internal:443",),
                )

        self.assertEqual(token, "temporary-token")
        request = opener.open.call_args.args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(
            parse_qs(request.data.decode("utf-8")),
            {
                "grant_type": ["password"],
                "username": ["user"],
                "password": ["password"],
                "scope": ["service.read"],
            },
        )
        self.assertIn("Authorization", request.headers)

    def test_token_url_must_remain_allow_listed(self) -> None:
        with self.assertRaisesRegex(OAuthTokenError, "no longer allow-listed"):
            acquire_password_grant_token(
                "https://identity.example.internal/oauth/token",
                "basic",
                "",
                "not-used",
                ("https://other.example.internal:443",),
            )


if __name__ == "__main__":
    unittest.main()
