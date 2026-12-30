import json
import os
from collections.abc import Mapping
from uuid import uuid4

from cryptography.fernet import Fernet, InvalidToken
import keyring
from keyring.errors import KeyringError


_SECRET_KEY_VARIABLE = "PULSECHECK_SECRET_KEY"
_KEYRING_PREFIX = "keyring:"
_KEYRING_SERVICE = "PulseCheck OAuth"
_OS_KEYRING_BACKENDS = {
    ("keyring.backends.Windows", "WinVaultKeyring"),
    ("keyring.backends.macOS", "Keyring"),
    ("keyring.backends.SecretService", "Keyring"),
}


class CredentialVaultError(RuntimeError):
    pass


def _fernet() -> Fernet:
    key = os.environ.get(_SECRET_KEY_VARIABLE)
    if not key:
        raise CredentialVaultError(
            f"Set {_SECRET_KEY_VARIABLE} before saving or using OAuth credentials."
        )
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as error:
        raise CredentialVaultError(
            f"{_SECRET_KEY_VARIABLE} must be a valid Fernet key."
        ) from error


def encrypt_credentials(credentials: Mapping[str, str]) -> str:
    try:
        payload = json.dumps(
            dict(credentials),
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        return _fernet().encrypt(payload).decode("ascii")
    except (TypeError, UnicodeError) as error:
        raise CredentialVaultError("OAuth credentials could not be encrypted.") from error


def decrypt_credentials(encrypted_credentials: str) -> dict[str, str]:
    try:
        if encrypted_credentials.startswith(_KEYRING_PREFIX):
            entry = encrypted_credentials[len(_KEYRING_PREFIX):]
            backend = _os_keyring()
            payload = backend.get_password(_KEYRING_SERVICE, entry)
            if payload is None:
                raise CredentialVaultError("The OAuth credentials are missing from the OS keyring.")
        else:
            payload = _fernet().decrypt(encrypted_credentials.encode("ascii"))
        credentials = json.loads(payload)
    except InvalidToken as error:
        raise CredentialVaultError(
            "OAuth credentials could not be decrypted; verify the configured encryption key."
        ) from error
    except (UnicodeError, json.JSONDecodeError, KeyringError, OSError) as error:
        raise CredentialVaultError(
            "OAuth credentials could not be read; verify the credential store and encryption key."
        ) from error
    if (
        not isinstance(credentials, dict)
        or any(not isinstance(key, str) or not isinstance(value, str) for key, value in credentials.items())
    ):
        raise CredentialVaultError("The stored OAuth credential record is invalid.")
    return credentials


def _os_keyring():
    backend = keyring.get_keyring()
    if (type(backend).__module__, type(backend).__name__) not in _OS_KEYRING_BACKENDS:
        raise CredentialVaultError("A supported OS credential keyring is unavailable.")
    return backend


def store_credentials(credentials: Mapping[str, str], storage: str) -> str:
    if storage == "encrypted":
        return encrypt_credentials(credentials)
    if storage != "keyring":
        raise CredentialVaultError("The OAuth credential store is unsupported.")
    entry = uuid4().hex
    try:
        payload = json.dumps(dict(credentials), ensure_ascii=False, separators=(",", ":"))
        _os_keyring().set_password(_KEYRING_SERVICE, entry, payload)
    except (KeyringError, OSError, TypeError, UnicodeError) as error:
        raise CredentialVaultError("Could not save credentials to the OS keyring.") from error
    return _KEYRING_PREFIX + entry


def delete_keyring_credentials(reference: str) -> None:
    if not reference.startswith(_KEYRING_PREFIX):
        return
    try:
        _os_keyring().delete_password(_KEYRING_SERVICE, reference[len(_KEYRING_PREFIX):])
    except (KeyringError, OSError) as error:
        raise CredentialVaultError("Could not remove credentials from the OS keyring.") from error
