"""
OAuth service for Google Gmail authorization.

Handles:
- Authorization URL generation with CSRF state parameter
- Authorization code exchange for access + refresh tokens
- Access token refresh
- Token revocation
"""
from __future__ import annotations

import json
import secrets
from typing import Any

import httpx
import structlog
from google_auth_oauthlib.flow import Flow

logger = structlog.get_logger(__name__)

SCOPES: list[str] = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.send",
]

_GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
_GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"


class OAuthError(Exception):
    """Raised when an OAuth operation fails."""


class OAuthService:
    """
    Google OAuth 2.0 service.

    Args:
        client_id:      Google OAuth client ID.
        client_secret:  Google OAuth client secret.
        redirect_uri:   The redirect URI registered in Google Cloud Console
                        (e.g. "https://yourapp.com/api/v1/accounts/oauth/callback").
        state_store:    Optional dict-like object for persisting state → account_id
                        mappings between the redirect steps. When None an in-process
                        dict is used (not suitable for multi-process deployments –
                        pass a Redis-backed store in production).
    """

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        state_store: Any | None = None,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._redirect_uri = redirect_uri
        # In production replace with a Redis-backed state store
        self._state_store: dict[str, str] = state_store if state_store is not None else {}

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _make_flow(self) -> Flow:
        """Build a google-auth-oauthlib Flow from client secrets."""
        client_config = {
            "web": {
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": _GOOGLE_TOKEN_URL,
                "redirect_uris": [self._redirect_uri],
            }
        }
        flow = Flow.from_client_config(
            client_config,
            scopes=SCOPES,
            redirect_uri=self._redirect_uri,
        )
        return flow

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_authorization_url(self, account_id: str) -> str:
        """
        Generate a Google OAuth 2.0 authorization URL.

        A random CSRF state token is generated and stored against *account_id*.
        The state token is embedded in the URL and verified in
        :meth:`exchange_code`.

        Args:
            account_id: Internal EmailAccount UUID (stringified) so we can
                        reconnect the callback to the right account.

        Returns:
            Full authorization URL to redirect the user to.
        """
        state = secrets.token_urlsafe(32)
        self._state_store[state] = account_id

        flow = self._make_flow()
        auth_url, _ = flow.authorization_url(
            access_type="offline",
            include_granted_scopes="true",
            prompt="consent",
            state=state,
        )
        logger.info("oauth_authorization_url_generated", account_id=account_id)
        return auth_url

    def exchange_code(self, code: str, state: str) -> dict[str, Any]:
        """
        Exchange an authorization code for access and refresh tokens.

        Args:
            code:  The ``code`` query parameter returned by Google.
            state: The ``state`` query parameter; validated against the store.

        Returns:
            Dict containing:
                - account_id (str)
                - access_token (str)
                - refresh_token (str)
                - token_uri (str)
                - scopes (list[str])
                - expiry (str ISO-8601 or None)

        Raises:
            OAuthError: If state is invalid or token exchange fails.
        """
        account_id = self._state_store.pop(state, None)
        if account_id is None:
            logger.warning("oauth_invalid_state", state=state[:8])
            raise OAuthError("Invalid or expired OAuth state parameter.")

        flow = self._make_flow()
        try:
            flow.fetch_token(code=code)
        except Exception as exc:
            logger.error("oauth_code_exchange_failed", error=str(exc))
            raise OAuthError(f"Token exchange failed: {exc}") from exc

        creds = flow.credentials
        result = {
            "account_id": account_id,
            "access_token": creds.token,
            "refresh_token": creds.refresh_token,
            "token_uri": creds.token_uri,
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "scopes": list(creds.scopes or SCOPES),
            "expiry": creds.expiry.isoformat() if creds.expiry else None,
        }
        logger.info("oauth_code_exchanged", account_id=account_id)
        return result

    def refresh_access_token(self, refresh_token: str) -> dict[str, Any]:
        """
        Obtain a new access token using a refresh token.

        Uses a direct HTTP call so it works without an active Flow object.

        Args:
            refresh_token: Long-lived refresh token.

        Returns:
            Dict with keys: access_token, expires_in, token_type, scope.

        Raises:
            OAuthError: If the refresh fails (e.g. revoked token).
        """
        payload = {
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
        try:
            resp = httpx.post(_GOOGLE_TOKEN_URL, data=payload, timeout=15)
            resp.raise_for_status()
            data: dict = resp.json()
        except httpx.HTTPStatusError as exc:
            logger.error("oauth_refresh_failed", status=exc.response.status_code)
            raise OAuthError(f"Token refresh failed ({exc.response.status_code}): {exc.response.text}") from exc
        except Exception as exc:
            logger.error("oauth_refresh_error", error=str(exc))
            raise OAuthError(f"Token refresh error: {exc}") from exc

        logger.info("oauth_token_refreshed")
        return data

    def revoke_token(self, token: str) -> None:
        """
        Revoke an access or refresh token with Google.

        Args:
            token: The token to revoke.

        Raises:
            OAuthError: If revocation fails.
        """
        try:
            resp = httpx.post(
                _GOOGLE_REVOKE_URL,
                params={"token": token},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=10,
            )
            if resp.status_code not in (200, 204):
                logger.warning("oauth_revoke_non_200", status=resp.status_code)
                raise OAuthError(f"Token revocation returned status {resp.status_code}")
        except httpx.RequestError as exc:
            logger.error("oauth_revoke_request_error", error=str(exc))
            raise OAuthError(f"Network error during revocation: {exc}") from exc

        logger.info("oauth_token_revoked")
