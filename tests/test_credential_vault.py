import os
import unittest
from unittest.mock import MagicMock, patch

from cryptography.fernet import Fernet

from pulsecheck.credential_vault import (
    CredentialVaultError,
    decrypt_credentials,
    encrypt_credentials,
    store_credentials,
    delete_keyring_credentials,
)


class CredentialVaultTests(unittest.TestCase):
    def test_keyring_reference_does_not_contain_secrets(self) -> None:
        backend = MagicMock()
        backend.get_password.return_value = '{"client_id":"client","client_secret":"synthetic"}'
        with patch("pulsecheck.credential_vault._os_keyring", return_value=backend):
            reference = store_credentials({"client_id": "client", "client_secret": "synthetic"}, "keyring")
            self.assertNotIn("synthetic", reference)
            self.assertEqual(decrypt_credentials(reference)["client_secret"], "synthetic")
            delete_keyring_credentials(reference)
        backend.set_password.assert_called_once()
        backend.delete_password.assert_called_once()

    def test_unavailable_keyring_does_not_fall_back_to_database(self) -> None:
        with patch("pulsecheck.credential_vault._os_keyring", side_effect=CredentialVaultError("unavailable")):
            with self.assertRaisesRegex(CredentialVaultError, "unavailable"):
                store_credentials({"client_id": "client", "client_secret": "secret"}, "keyring")

    def test_credentials_are_encrypted_and_round_trip(self) -> None:
        key = Fernet.generate_key().decode("ascii")
        credentials = {
            "client_id": "client-id",
            "client_secret": "client-secret",
            "username": "user",
            "password": "password",
        }
        with patch.dict(os.environ, {"PULSECHECK_SECRET_KEY": key}):
            encrypted = encrypt_credentials(credentials)
            self.assertNotIn("client-secret", encrypted)
            self.assertNotIn("password", encrypted)
            self.assertEqual(decrypt_credentials(encrypted), credentials)

    def test_missing_or_invalid_key_fails_explicitly(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(CredentialVaultError, "PULSECHECK_SECRET_KEY"):
                encrypt_credentials({"client_secret": "secret"})

        with patch.dict(os.environ, {"PULSECHECK_SECRET_KEY": "invalid"}):
            with self.assertRaisesRegex(CredentialVaultError, "valid Fernet key"):
                encrypt_credentials({"client_secret": "secret"})

    def test_credentials_cannot_be_decrypted_with_a_different_key(self) -> None:
        original_key = Fernet.generate_key().decode("ascii")
        wrong_key = Fernet.generate_key().decode("ascii")
        with patch.dict(os.environ, {"PULSECHECK_SECRET_KEY": original_key}):
            encrypted = encrypt_credentials({"client_secret": "secret"})
        with patch.dict(os.environ, {"PULSECHECK_SECRET_KEY": wrong_key}):
            with self.assertRaisesRegex(CredentialVaultError, "could not be decrypted"):
                decrypt_credentials(encrypted)


if __name__ == "__main__":
    unittest.main()
