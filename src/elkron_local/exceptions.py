"""Exception hierarchy for Elkron IT500WEB local client."""

from __future__ import annotations


class ElkronLocalError(Exception):
    """Base exception for all local Elkron client errors."""


class ConnectionError_(ElkronLocalError):
    """The panel could not be reached."""


class InvalidAuth(ElkronLocalError):
    """The web user or password was refused."""


class PanelBusy(ElkronLocalError):
    """Another session (web page, app, Hi-Connect) holds the only session."""

    def __init__(self, message: str = "Panel is busy", locked_for: int | None = None) -> None:
        super().__init__(message)
        self.locked_for = locked_for


class NotReady(ElkronLocalError):
    """Panel states not available yet (NAK from detailedstates.cgi)."""


class SessionLost(ElkronLocalError):
    """Session expired or was dropped (HTTP 404)."""


class AccessDenied(ElkronLocalError):
    """Operation requires higher access level than the current session."""


class CommandRefused(ElkronLocalError):
    """Panel refused the command (NAK response)."""


class InvalidCode(ElkronLocalError):
    """access.cgi refused the user code."""

    def __init__(self, message: str = "Invalid code", locked_for: int | None = None) -> None:
        super().__init__(message)
        self.locked_for = locked_for
