"""
Encryption service using Fernet symmetric encryption.
Handles all sensitive credential storage (OAuth tokens, etc.).
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

import structlog

logger = structlog.get_logger(__name__)


class EncryptionError(Exception):
    """Raised when encryption or decryption fails."""


class EncryptionService:
    """
    Symmetric encryption service backed by Fernet (AES-128-CBC + HMAC-SHA256).
    Relies on ENCRYPTION_KEY from application settings.
    """

    def __init__(self, encryption_key: str) -> None:
        """
        Args:
            encryption_key: Base64-url-encoded 32-byte Fernet key.
                            Load from settings.ENCRYPTION_KEY.
        """
        try:
            self._fernet = Fernet(encryption_key.encode() if isinstance(encryption_key, str) else encryption_key)
        except (ValueError, Exception) as exc:
            raise EncryptionError(f"Invalid encryption key: {exc}") from exc
        logger.debug("EncryptionService initialised")

    # ------------------------------------------------------------------
    # Core encryption / decryption
    # ------------------------------------------------------------------

    def encrypt(self, plaintext: str) -> str:
        """
        Encrypt a plaintext string.

        Args:
            plaintext: UTF-8 string to encrypt.

        Returns:
            Base64-url-encoded ciphertext string.
        """
        try:
            token: bytes = self._fernet.encrypt(plaintext.encode("utf-8"))
            return token.decode("utf-8")
        except Exception as exc:
            logger.error("encrypt_failed", error=str(exc))
            raise EncryptionError(f"Encryption failed: {exc}") from exc

    def decrypt(self, ciphertext: str) -> str:
        """
        Decrypt a Fernet ciphertext string.

        Args:
            ciphertext: Previously encrypted string returned by :meth:`encrypt`.

        Returns:
            Original plaintext string.

        Raises:
            EncryptionError: If the token is invalid or tampered.
        """
        try:
            plaintext: bytes = self._fernet.decrypt(
                ciphertext.encode("utf-8") if isinstance(ciphertext, str) else ciphertext
            )
            return plaintext.decode("utf-8")
        except InvalidToken as exc:
            logger.error("decrypt_failed_invalid_token")
            raise EncryptionError("Decryption failed: token is invalid or tampered") from exc
        except Exception as exc:
            logger.error("decrypt_failed", error=str(exc))
            raise EncryptionError(f"Decryption failed: {exc}") from exc

    # ------------------------------------------------------------------
    # Dict helpers
    # ------------------------------------------------------------------

    def encrypt_dict(self, data: dict[str, Any]) -> str:
        """
        JSON-serialize *data* then encrypt the resulting string.

        Args:
            data: Arbitrary JSON-serialisable dict.

        Returns:
            Encrypted string safe for DB storage.
        """
        try:
            serialised = json.dumps(data, separators=(",", ":"), default=str)
        except (TypeError, ValueError) as exc:
            raise EncryptionError(f"Failed to serialize dict for encryption: {exc}") from exc
        return self.encrypt(serialised)

    def decrypt_dict(self, ciphertext: str) -> dict[str, Any]:
        """
        Decrypt ciphertext and JSON-deserialise the result.

        Args:
            ciphertext: Value previously returned by :meth:`encrypt_dict`.

        Returns:
            The original dict.
        """
        plaintext = self.decrypt(ciphertext)
        try:
            return json.loads(plaintext)
        except json.JSONDecodeError as exc:
            raise EncryptionError(f"Decrypted data is not valid JSON: {exc}") from exc

    # ------------------------------------------------------------------
    # Key management
    # ------------------------------------------------------------------

    @classmethod
    def generate_key(cls) -> str:
        """
        Generate a new Fernet-compatible key.

        Returns:
            URL-safe base64-encoded 32-byte key string.
            Store this in your secrets manager / environment variable.
        """
        key: bytes = Fernet.generate_key()
        return key.decode("utf-8")

    # ------------------------------------------------------------------
    # Hashing (deduplication, lookup)
    # ------------------------------------------------------------------

    @staticmethod
    def hash_value(value: str) -> str:
        """
        Compute a stable SHA-256 hex digest of *value*.

        Use for deduplication indexes (e.g. gmail_message_id lookup)
        where the original value need not be recovered but equality must
        be checkable.

        Args:
            value: Arbitrary string.

        Returns:
            64-character lowercase hex string.
        """
        return hashlib.sha256(value.encode("utf-8")).hexdigest()
