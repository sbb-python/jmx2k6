import base64
import json
import logging
from urllib.error import HTTPError, URLError
from urllib.parse import quote_plus, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .credential_vault import CredentialVaultError, decrypt_credentials
from .target_policy import is_allowed_service_target_url

logger = logging.getLogger(__name__)
_MAX_TOKEN_RESPONSE_BYTES = 64 * 1024
_MAX_ACCESS_TOKEN_LENGTH = 16_384
_TOKEN_REQUEST_TIMEOUT_SECONDS = 10


class OAuthTokenError(RuntimeError):
    pass


class _RejectRedirects(HTTPRedirectHandler):
    def redirect_request(
        self,
        _request,
        _file_pointer,
        _code,
        _message,
        _headers,
        _new_url,
    ):
        del _request, _file_pointer, _code, _message, _headers, _new_url
        return None


def _validate_token_url(
    token_url: str,
    allowed_target_origins: tuple[str, ...],
) -> None:
    if not is_allowed_service_target_url(token_url, allowed_target_origins):
        raise OAuthTokenError("The OAuth token URL origin is no longer allow-listed.")
    parsed = urlsplit(token_url)
    if parsed.scheme != "https" and parsed.hostname not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        raise OAuthTokenError("OAuth token URLs must use HTTPS.")


def acquire_password_grant_token(
    token_url: str,
    client_auth_method: str,
    scopes: str,
    credentials_encrypted: str,
    allowed_target_origins: tuple[str, ...],
) -> str:
    return acquire_oauth_token(
        token_url, client_auth_method, scopes, credentials_encrypted,
        allowed_target_origins, "password",
    )


def acquire_oauth_token(
    token_url: str,
    client_auth_method: str,
    scopes: str,
    credentials_encrypted: str,
    allowed_target_origins: tuple[str, ...],
    grant_type: str,
) -> str:
    _validate_token_url(token_url, allowed_target_origins)
    try:
        credentials = decrypt_credentials(credentials_encrypted)
    except CredentialVaultError as error:
        raise OAuthTokenError(str(error)) from error

    if grant_type not in {"password", "client_credentials"}:
        raise OAuthTokenError("The OAuth grant type is unsupported.")
    required_keys = {"client_id", "client_secret"}
    if grant_type == "password":
        required_keys.update({"username", "password"})
    if not required_keys.issubset(credentials):
        raise OAuthTokenError("The OAuth credential profile is incomplete.")

    form = {"grant_type": grant_type}
    if grant_type == "password":
        form.update(username=credentials["username"], password=credentials["password"])
    if scopes:
        form["scope"] = scopes
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if client_auth_method == "basic":
        client_id = quote_plus(credentials["client_id"])
        client_secret = quote_plus(credentials["client_secret"])
        authorization = base64.b64encode(
            f"{client_id}:{client_secret}".encode("ascii")
        ).decode("ascii")
        headers["Authorization"] = f"Basic {authorization}"
    elif client_auth_method == "post":
        form["client_id"] = credentials["client_id"]
        form["client_secret"] = credentials["client_secret"]
    else:
        raise OAuthTokenError("The OAuth client authentication method is unsupported.")

    request = Request(
        token_url,
        data=urlencode(form).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    opener = build_opener(_RejectRedirects())
    try:
        with opener.open(
            request,
            timeout=_TOKEN_REQUEST_TIMEOUT_SECONDS,
        ) as response:
            response_body = response.read(_MAX_TOKEN_RESPONSE_BYTES + 1)
    except HTTPError as error:
        logger.warning("OAuth token endpoint returned HTTP %s.", error.code)
        raise OAuthTokenError(
            f"OAuth token endpoint returned HTTP {error.code}."
        ) from error
    except (TimeoutError, URLError, OSError) as error:
        logger.warning("OAuth token request could not be completed.")
        raise OAuthTokenError(
            "The OAuth token request could not be completed; check the token URL and connectivity."
        ) from error

    if len(response_body) > _MAX_TOKEN_RESPONSE_BYTES:
        raise OAuthTokenError("OAuth token response exceeded the size limit.")
    try:
        payload = json.loads(response_body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise OAuthTokenError("OAuth token endpoint returned invalid JSON.") from error
    if not isinstance(payload, dict):
        raise OAuthTokenError("OAuth token endpoint returned an invalid response.")
    access_token = payload.get("access_token")
    token_type = payload.get("token_type", "Bearer")
    if (
        not isinstance(access_token, str)
        or not access_token
        or len(access_token) > _MAX_ACCESS_TOKEN_LENGTH
        or not isinstance(token_type, str)
        or token_type.casefold() != "bearer"
    ):
        raise OAuthTokenError(
            "OAuth token response must contain a supported Bearer access token."
        )
    return access_token
