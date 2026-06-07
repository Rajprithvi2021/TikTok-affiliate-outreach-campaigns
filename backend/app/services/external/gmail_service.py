"""
Gmail API service.

Wraps the Google Gmail REST API with:
- OAuth credential management (decrypt → use → re-encrypt after refresh)
- Pub/Sub push watch setup / renewal
- Message parsing to a typed dataclass
- Tenacity retry on quota / rate-limit errors
- Structured logging via structlog
"""
from __future__ import annotations

import base64
import email as email_lib
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Any, List, Optional

import structlog
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import Resource, build
from googleapiclient.errors import HttpError
from tenacity import (
    after_log,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from app.services.utilities.encryption import EncryptionService

logger = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Typed result dataclass
# ---------------------------------------------------------------------------

@dataclass
class ParsedMessage:
    id: str
    thread_id: str
    from_email: str
    to_emails: List[str]
    cc_emails: List[str]
    subject: str
    body_text: str
    body_html: str
    snippet: str
    sent_at: Optional[datetime]
    labels: List[str]


# ---------------------------------------------------------------------------
# Retry predicates
# ---------------------------------------------------------------------------

def _is_retryable(exc: Exception) -> bool:
    """Return True for transient Gmail API errors."""
    if isinstance(exc, HttpError):
        return exc.resp.status in (429, 500, 503)
    return False


_RETRY_POLICY = dict(
    retry=retry_if_exception(_is_retryable),
    wait=wait_exponential(multiplier=1, min=2, max=60),
    stop=stop_after_attempt(5),
    after=after_log(logging.getLogger(__name__), logging.WARNING),
    reraise=True,
)


# ---------------------------------------------------------------------------
# EmailAccount duck-type (avoids circular import with DB models)
# ---------------------------------------------------------------------------

class _EmailAccount:
    """Minimal interface expected from the EmailAccount ORM model."""

    id: Any
    email: str
    oauth_credentials_encrypted: str
    credentials_updated_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------

class GmailService:
    """
    High-level Gmail operations for a single connected email account.

    Args:
        account:            ORM EmailAccount instance.
        encryption_service: EncryptionService used to decrypt / re-encrypt
                            OAuth credentials stored in the DB.
    """

    SCOPES = [
        "https://www.googleapis.com/auth/gmail.modify",
        "https://www.googleapis.com/auth/gmail.send",
    ]

    def __init__(self, account: Any, encryption_service: EncryptionService) -> None:
        self.account = account
        self._enc = encryption_service
        self._service: Optional[Resource] = None
        self._credentials: Optional[Credentials] = None
        self._log = logger.bind(account=account.email)

    # ------------------------------------------------------------------
    # Client construction
    # ------------------------------------------------------------------

    def _build_client(self) -> Resource:
        """
        Decrypt stored OAuth credentials, optionally refresh the access token,
        then build and cache a Gmail API Resource object.
        """
        creds_dict: dict = self._enc.decrypt_dict(self.account.oauth_credentials_encrypted)

        credentials = Credentials(
            token=creds_dict.get("access_token"),
            refresh_token=creds_dict.get("refresh_token"),
            token_uri=creds_dict.get("token_uri", "https://oauth2.googleapis.com/token"),
            client_id=creds_dict.get("client_id"),
            client_secret=creds_dict.get("client_secret"),
            scopes=creds_dict.get("scopes", self.SCOPES),
        )

        # Restore expiry if available
        if creds_dict.get("expiry"):
            try:
                credentials.expiry = datetime.fromisoformat(creds_dict["expiry"])
            except (ValueError, TypeError):
                pass

        self._credentials = credentials
        self._refresh_token_if_needed()

        service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
        self._service = service
        self._log.debug("gmail_client_built")
        return service

    def _get_service(self) -> Resource:
        """Return cached service or build a new one."""
        if self._service is None:
            self._build_client()
        return self._service  # type: ignore[return-value]

    def _refresh_token_if_needed(self) -> None:
        """Refresh the access token if it has expired or is about to expire."""
        creds = self._credentials
        if creds is None:
            return

        if creds.expired or creds.expiry is None:
            self._log.info("gmail_token_refreshing")
            creds.refresh(GoogleAuthRequest())
            self._persist_credentials(creds)
            self._log.info("gmail_token_refreshed")

    def _persist_credentials(self, creds: Credentials) -> None:
        """
        Re-encrypt and persist updated credentials back to the account object.
        Callers are responsible for committing the DB session.
        """
        creds_dict = {
            "access_token": creds.token,
            "refresh_token": creds.refresh_token,
            "token_uri": creds.token_uri,
            "client_id": creds.client_id,
            "client_secret": creds.client_secret,
            "scopes": list(creds.scopes or self.SCOPES),
            "expiry": creds.expiry.isoformat() if creds.expiry else None,
        }
        self.account.oauth_credentials_encrypted = self._enc.encrypt_dict(creds_dict)
        self.account.credentials_updated_at = datetime.now(timezone.utc)

    # ------------------------------------------------------------------
    # Thread / message retrieval
    # ------------------------------------------------------------------

    @retry(**_RETRY_POLICY)
    def get_thread(self, gmail_thread_id: str) -> dict:
        """
        Retrieve a full Gmail thread including all messages.

        Returns:
            Raw Gmail API Thread resource dict.
        """
        service = self._get_service()
        self._log.debug("gmail_get_thread", thread_id=gmail_thread_id)
        try:
            result = (
                service.users()
                .threads()
                .get(userId="me", id=gmail_thread_id, format="full")
                .execute()
            )
            self._log.debug("gmail_get_thread_ok", thread_id=gmail_thread_id)
            return result
        except HttpError as exc:
            self._log.error("gmail_get_thread_error", thread_id=gmail_thread_id, status=exc.resp.status)
            raise

    @retry(**_RETRY_POLICY)
    def get_message(self, gmail_message_id: str) -> dict:
        """
        Retrieve a single Gmail message by its message ID.

        Returns:
            Raw Gmail API Message resource dict.
        """
        service = self._get_service()
        self._log.debug("gmail_get_message", message_id=gmail_message_id)
        try:
            result = (
                service.users()
                .messages()
                .get(userId="me", id=gmail_message_id, format="full")
                .execute()
            )
            self._log.debug("gmail_get_message_ok", message_id=gmail_message_id)
            return result
        except HttpError as exc:
            self._log.error("gmail_get_message_error", message_id=gmail_message_id, status=exc.resp.status)
            raise

    @retry(**_RETRY_POLICY)
    def list_unread_messages(self, max_results: int = 100) -> List[dict]:
        """
        List unread messages in INBOX. Used as a polling fallback when Pub/Sub
        push is unavailable.

        Returns:
            List of minimal message stubs (id, threadId only).
            Callers should call :meth:`get_message` for full content.
        """
        service = self._get_service()
        self._log.debug("gmail_list_unread", max_results=max_results)
        try:
            response = (
                service.users()
                .messages()
                .list(
                    userId="me",
                    labelIds=["INBOX", "UNREAD"],
                    maxResults=max_results,
                )
                .execute()
            )
            messages = response.get("messages", [])
            self._log.info("gmail_list_unread_ok", count=len(messages))
            return messages
        except HttpError as exc:
            self._log.error("gmail_list_unread_error", status=exc.resp.status)
            raise

    # ------------------------------------------------------------------
    # Parsing
    # ------------------------------------------------------------------

    def parse_message(self, raw_message: dict) -> ParsedMessage:
        """
        Parse a raw Gmail API message resource into a :class:`ParsedMessage`.

        Handles multipart and nested message structures. Falls back to empty
        strings when parts are missing.
        """
        headers: dict[str, str] = {
            h["name"].lower(): h["value"]
            for h in raw_message.get("payload", {}).get("headers", [])
        }

        def _addr_list(header_value: str) -> List[str]:
            """Split a comma-separated address header into a list."""
            if not header_value:
                return []
            return [a.strip() for a in header_value.split(",") if a.strip()]

        from_email = headers.get("from", "")
        to_emails = _addr_list(headers.get("to", ""))
        cc_emails = _addr_list(headers.get("cc", ""))
        subject = headers.get("subject", "")

        # Parse date
        sent_at: Optional[datetime] = None
        date_str = headers.get("date", "")
        if date_str:
            try:
                import email.utils as eu
                parsed_ts = eu.parsedate_to_datetime(date_str)
                sent_at = parsed_ts.astimezone(timezone.utc)
            except Exception:
                pass
        if sent_at is None and raw_message.get("internalDate"):
            ts_ms = int(raw_message["internalDate"])
            sent_at = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc)

        body_text, body_html = self._extract_body(raw_message.get("payload", {}))

        return ParsedMessage(
            id=raw_message.get("id", ""),
            thread_id=raw_message.get("threadId", ""),
            from_email=from_email,
            to_emails=to_emails,
            cc_emails=cc_emails,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            snippet=raw_message.get("snippet", ""),
            sent_at=sent_at,
            labels=raw_message.get("labelIds", []),
        )

    def _extract_body(self, payload: dict) -> tuple[str, str]:
        """
        Recursively extract text/plain and text/html body parts from a Gmail
        message payload.
        """
        text_parts: List[str] = []
        html_parts: List[str] = []

        def _decode(data: str) -> str:
            if not data:
                return ""
            return base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="replace")

        mime_type = payload.get("mimeType", "")

        if mime_type == "text/plain":
            text_parts.append(_decode(payload.get("body", {}).get("data", "")))
        elif mime_type == "text/html":
            html_parts.append(_decode(payload.get("body", {}).get("data", "")))
        elif mime_type.startswith("multipart/"):
            for part in payload.get("parts", []):
                t, h = self._extract_body(part)
                text_parts.append(t)
                html_parts.append(h)

        return "\n".join(filter(None, text_parts)), "\n".join(filter(None, html_parts))

    # ------------------------------------------------------------------
    # Sending
    # ------------------------------------------------------------------

    @retry(**_RETRY_POLICY)
    def send_reply(
        self,
        thread_id: str,
        to_email: str,
        subject: str,
        body: str,
        in_reply_to: str,
    ) -> str:
        """
        Send an email reply within an existing thread.

        Args:
            thread_id:    Gmail thread ID to attach the reply to.
            to_email:     Recipient email address.
            subject:      Subject line (should include "Re: " prefix if replying).
            body:         Plain-text body.
            in_reply_to:  Message-ID header value of the message being replied to.

        Returns:
            Gmail message ID of the sent message.
        """
        service = self._get_service()
        self._log.info("gmail_send_reply", thread_id=thread_id, to=to_email)

        msg = MIMEMultipart("alternative")
        msg["To"] = to_email
        msg["Subject"] = subject if subject.startswith("Re:") else f"Re: {subject}"
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
        msg.attach(MIMEText(body, "plain", "utf-8"))

        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")

        try:
            result = (
                service.users()
                .messages()
                .send(userId="me", body={"raw": raw, "threadId": thread_id})
                .execute()
            )
            sent_id = result["id"]
            self._log.info("gmail_send_reply_ok", thread_id=thread_id, sent_message_id=sent_id)
            return sent_id
        except HttpError as exc:
            self._log.error("gmail_send_reply_error", thread_id=thread_id, status=exc.resp.status)
            raise

    # ------------------------------------------------------------------
    # Label management
    # ------------------------------------------------------------------

    @retry(**_RETRY_POLICY)
    def mark_as_read(self, thread_id: str) -> None:
        """Remove the UNREAD label from all messages in the thread."""
        service = self._get_service()
        self._log.debug("gmail_mark_read", thread_id=thread_id)
        try:
            service.users().threads().modify(
                userId="me",
                id=thread_id,
                body={"removeLabelIds": ["UNREAD"]},
            ).execute()
            self._log.debug("gmail_mark_read_ok", thread_id=thread_id)
        except HttpError as exc:
            self._log.error("gmail_mark_read_error", thread_id=thread_id, status=exc.resp.status)
            raise

    @retry(**_RETRY_POLICY)
    def mark_as_unread(self, thread_id: str) -> None:
        """Add the UNREAD label to all messages in the thread."""
        service = self._get_service()
        self._log.debug("gmail_mark_unread", thread_id=thread_id)
        try:
            service.users().threads().modify(
                userId="me",
                id=thread_id,
                body={"addLabelIds": ["UNREAD"]},
            ).execute()
            self._log.debug("gmail_mark_unread_ok", thread_id=thread_id)
        except HttpError as exc:
            self._log.error("gmail_mark_unread_error", thread_id=thread_id, status=exc.resp.status)
            raise

    # ------------------------------------------------------------------
    # Pub/Sub watch
    # ------------------------------------------------------------------

    @retry(**_RETRY_POLICY)
    def setup_watch(self, topic_name: str) -> dict:
        """
        Register a Gmail push-notification watch on the account's INBOX.

        Args:
            topic_name: Fully-qualified Pub/Sub topic name,
                        e.g. "projects/my-project/topics/gmail-push".

        Returns:
            Gmail API Watch response dict (contains historyId, expiration).
        """
        service = self._get_service()
        self._log.info("gmail_setup_watch", topic=topic_name)
        try:
            result = service.users().watch(
                userId="me",
                body={
                    "topicName": topic_name,
                    "labelIds": ["INBOX"],
                    "labelFilterAction": "include",
                },
            ).execute()
            self._log.info(
                "gmail_setup_watch_ok",
                expiration=result.get("expiration"),
                history_id=result.get("historyId"),
            )
            return result
        except HttpError as exc:
            self._log.error("gmail_setup_watch_error", status=exc.resp.status)
            raise

    @retry(**_RETRY_POLICY)
    def stop_watch(self) -> None:
        """Stop Pub/Sub push notifications for the account."""
        service = self._get_service()
        self._log.info("gmail_stop_watch")
        try:
            service.users().stop(userId="me").execute()
            self._log.info("gmail_stop_watch_ok")
        except HttpError as exc:
            self._log.error("gmail_stop_watch_error", status=exc.resp.status)
            raise

    def renew_watch(self, topic_name: str) -> dict:
        """
        Renew an expiring Gmail watch. Equivalent to calling setup_watch again;
        Gmail automatically replaces the existing watch.

        Returns:
            New watch response dict.
        """
        self._log.info("gmail_renew_watch", topic=topic_name)
        return self.setup_watch(topic_name)

    # ------------------------------------------------------------------
    # History (incremental sync)
    # ------------------------------------------------------------------

    @retry(**_RETRY_POLICY)
    def list_history(self, start_history_id: str, max_results: int = 100) -> dict:
        """
        List history records since *start_history_id*.

        Returns:
            Gmail API ListHistoryResponse dict.
        """
        service = self._get_service()
        self._log.debug("gmail_list_history", start_history_id=start_history_id)
        try:
            result = (
                service.users()
                .history()
                .list(
                    userId="me",
                    startHistoryId=start_history_id,
                    maxResults=max_results,
                    historyTypes=["messageAdded"],
                    labelId="INBOX",
                )
                .execute()
            )
            self._log.debug(
                "gmail_list_history_ok",
                record_count=len(result.get("history", [])),
            )
            return result
        except HttpError as exc:
            self._log.error("gmail_list_history_error", status=exc.resp.status)
            raise
