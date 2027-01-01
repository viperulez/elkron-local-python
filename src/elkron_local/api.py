"""HTTP client for Elkron IT500WEB alarm panels.

The IT500WEB module serves one session at a time, shared with the web
page and the mobile app. Two session modes:

- **Short sessions**: login, wait for fresh states, read, logout. The
  module is released between reads, so other clients can connect.
- **Open sessions**: login once, keep alive with refresh.cgi, read as
  often as needed. Other clients (web page, app) are locked out until
  close_session() is called.

Session management:
- The module's own web page holds an open session, reading once per second.
- After login, the module answers with a stale snapshot from the previous
  session. Fresh data arrives 0-2.6s later (sometimes >10s).
- Some sessions get NAK from detailedstates.cgi at first.
- A short read holds the session for SESSION_DURATION before reading.
- An open session waits SETTLE_DELAY, then retries NAK for READY_TIMEOUT.

Access levels:
- Base (1): status reading, connection test
- Code (2): arm/disarm, exclude/include, clock, history
- Master (4): enables (keys/users), contacts
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta

import aiohttp

from .const import (
    CGI_ACCESS,
    CGI_ACTIVATE,
    CGI_CLEAR_ENABLE,
    CGI_CONCHECK,
    CGI_DEACTIVATE,
    CGI_DETAILED_STATES,
    CGI_EXCLUDE,
    CGI_GET_BREAKINGS,
    CGI_GET_CLOCK,
    CGI_GET_CONTACTS,
    CGI_GET_ENABLE,
    CGI_GET_FAILURES,
    CGI_GET_HISTORY,
    CGI_GLOBAL_STATES,
    CGI_INCLUDE,
    CGI_INFO,
    CGI_LOGIN,
    CGI_LOGOUT,
    CGI_NETINFO,
    CGI_PLANT_STRUCTURE,
    CGI_REFRESH,
    CGI_SECTION,
    CGI_SET_CLOCK,
    CGI_SET_CONTACTS,
    CGI_SET_ENABLE,
    CGI_USER_INFO,
    CONTENT_TYPE_JSON,
    DEFAULT_TIMEOUT,
    HISTORY_PERIODS,
    LEVEL_CODE,
    LEVEL_MASTER,
    READY_TIMEOUT,
    RETRY_INTERVAL,
    SESSION_DURATION,
    SETTLE_DELAY,
)
from .exceptions import (
    AccessDenied,
    CommandRefused,
    ConnectionError_,
    ElkronLocalError,
    InvalidAuth,
    InvalidCode,
    NotReady,
    PanelBusy,
    SessionLost,
)
from .models import (
    ConnectionTest,
    Contact,
    Enable,
    Enables,
    HistoryEntry,
    Identity,
    PanelState,
    PlantStructure,
    build_clock_body,
    clean_address,
    parse_connection_test,
    parse_contacts,
    parse_enables,
    parse_history,
    parse_states,
    parse_structure,
    ENABLE_REMOTE_DISARM,
    ENABLE_TECHNICIAN,
)

_LOGGER = logging.getLogger(__name__)

HISTORY_TIMEOUT = 180.0
HISTORY_REFRESH_EVERY = 5.0
CONNECTION_TEST_TIMEOUT = 60.0
CLOCK_RECHECK = timedelta(minutes=1)


def hash_password(password: str) -> str:
    """Double-MD5 hash as the IT500WEB web page sends it: md5(md5(password))."""
    first = hashlib.md5(password.encode()).hexdigest()
    return hashlib.md5(first.encode()).hexdigest()


class IT500WebClient:
    """Async HTTP client for Elkron IT500WEB alarm panel modules.

    Args:
        session: aiohttp ClientSession (should use DummyCookieJar).
        host: Panel IP address or hostname.
        user: Web user name.
        password_hash: Double-MD5 hash from hash_password().
        timeout: HTTP request timeout in seconds.
        settle: Seconds to wait after login before first read.
        ready_timeout: Max seconds to retry NAK from detailedstates.cgi.
        session_duration: Seconds a short session holds before reading.
    """

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        user: str,
        password_hash: str,
        timeout: float = DEFAULT_TIMEOUT,
        settle: float = SETTLE_DELAY,
        ready_timeout: float = READY_TIMEOUT,
        session_duration: float = SESSION_DURATION,
    ) -> None:
        self._session = session
        self._base = host if host.startswith(("http://", "https://")) else f"http://{host}"
        self._base = self._base.rstrip("/")
        self._user = user
        self._password_hash = password_hash
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._settle = settle
        self._ready_timeout = ready_timeout
        self._session_duration = session_duration
        self._login_at = 0.0
        self._cookie: str | None = None
        self._open = False
        self._lock = asyncio.Lock()

    @property
    def connected(self) -> bool:
        """True while an open session is held."""
        return self._open

    async def _request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        *,
        cookie: bool = True,
        as_json: bool = False,
        wait: float | None = None,
    ) -> dict:
        headers: dict[str, str] = {}
        if cookie and self._cookie:
            headers["Cookie"] = f"TRACKID={self._cookie}"
        data = None
        if body is not None:
            data = json.dumps(body)
            headers["Content-Type"] = CONTENT_TYPE_JSON if as_json else "application/x-www-form-urlencoded; charset=UTF-8"
        limit = aiohttp.ClientTimeout(total=wait) if wait else self._timeout
        try:
            async with self._session.request(
                method, self._base + path, data=data, headers=headers, timeout=limit
            ) as response:
                status = response.status
                text = await response.text()
                set_cookie = response.headers.get("Set-Cookie", "")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise ConnectionError_(f"connection failed: {type(err).__name__}") from err
        if "TRACKID=" in set_cookie:
            self._cookie = set_cookie.split("TRACKID=", 1)[1].split(";", 1)[0]
        if status == 404:
            if cookie and self._cookie and path != CGI_USER_INFO and await self._session_valid():
                raise AccessDenied(f"{path}: above session level")
            raise SessionLost(f"{path}: session not valid")
        if status == 503:
            raise PanelBusy(f"{path}: module restarting")
        if status != 200:
            raise ElkronLocalError(f"{path}: HTTP {status}")
        try:
            payload = json.loads(text)
        except ValueError as err:
            raise ElkronLocalError(f"{path}: response is not JSON") from err
        return payload

    async def _session_valid(self) -> bool:
        try:
            payload = await self._request("GET", CGI_USER_INFO)
        except ElkronLocalError:
            return False
        return payload.get("result") == "ACK"

    async def _info(self) -> dict:
        """Cookie-less read of /sys/info.cgi — refreshes TRACKID."""
        payload = await self._request("GET", CGI_INFO, cookie=False)
        return payload.get("data") or {}

    async def is_busy(self) -> bool:
        """Check if another session is active."""
        return (await self._info()).get("sesstate", -1) != -1

    async def _login(self) -> None:
        info = await self._info()
        if info.get("sesstate", -1) != -1:
            raise PanelBusy(f"session in use (sesstate {info.get('sesstate')})")
        if not self._cookie:
            raise ElkronLocalError("no TRACKID from /sys/info.cgi")
        result = await self._request(
            "POST", CGI_LOGIN, {"user": self._user, "pwd": self._password_hash}
        )
        if result.get("result") != "ACK":
            if await self.is_busy():
                raise PanelBusy("session taken during login")
            raise InvalidAuth("web user or password refused")
        self._login_at = asyncio.get_running_loop().time()

    async def _logout(self) -> None:
        with suppress(ElkronLocalError, RuntimeError):
            await asyncio.shield(self._request("POST", CGI_LOGOUT, {}))

    @asynccontextmanager
    async def _logged_in(self) -> AsyncIterator[None]:
        async with self._lock:
            if self._open:
                try:
                    yield
                except SessionLost:
                    self._open = False
                    raise
                return
            await self._login()
            try:
                yield
            finally:
                await self._logout()

    async def _get_data(self, path: str) -> dict | None:
        payload = await self._request("GET", path)
        if payload.get("result") != "ACK":
            raise ElkronLocalError(f"{path}: {payload.get('result')}")
        return payload.get("data")

    async def _wait_ready(self, delay: float) -> dict | None:
        await asyncio.sleep(delay)
        loop = asyncio.get_running_loop()
        naks = 0
        while True:
            payload = await self._request("GET", CGI_DETAILED_STATES)
            elapsed = loop.time() - self._login_at
            if payload.get("result") == "ACK":
                _LOGGER.debug("States ready %.2fs after login, %d NAK", elapsed, naks)
                return payload.get("data")
            naks += 1
            if elapsed >= delay + self._ready_timeout:
                _LOGGER.debug("States not ready %.2fs after login, %d NAK", elapsed, naks)
                raise NotReady(f"detailedstates.cgi NAK after {self._ready_timeout}s")
            await asyncio.sleep(RETRY_INTERVAL)

    # --- Public API: reading ---

    async def read_identity(self) -> Identity:
        """Read module identification (no session needed for info.cgi)."""
        info = await self._info()
        async with self._logged_in():
            net = await self._get_data(CGI_NETINFO) or {}
        return Identity(
            mac=str(net.get("macadd", "")).lower(),
            model=str(info.get("cmodel", "")),
            firmware=str(info.get("cver", "")),
            backend=str(info.get("backend", "")),
        )

    async def read_structure(self) -> PlantStructure:
        """Read the plant structure: inputs, sectors, excludable inputs."""
        async with self._logged_in():
            return parse_structure(await self._get_data(CGI_PLANT_STRUCTURE) or {})

    async def _read_states(self, structure: PlantStructure, detailed: dict | None) -> PanelState:
        if not detailed:
            await self._get_data(CGI_PLANT_STRUCTURE)
            detailed = await self._get_data(CGI_DETAILED_STATES)
        global_data = await self._get_data(CGI_GLOBAL_STATES) or {}
        breakings = await self._get_data(CGI_GET_BREAKINGS) if global_data.get("A") else []
        failures = await self._get_data(CGI_GET_FAILURES) if global_data.get("F") else []
        return parse_states(global_data, detailed, structure, breakings or [], failures or [])

    async def _read_open(self, structure: PlantStructure) -> PanelState:
        loop = asyncio.get_running_loop()
        give_up = loop.time() + self._ready_timeout
        while True:
            payload = await self._request("GET", CGI_DETAILED_STATES)
            if payload.get("result") == "ACK":
                return await self._read_states(structure, payload.get("data"))
            if loop.time() >= give_up:
                raise NotReady(f"detailedstates.cgi NAK for {self._ready_timeout}s")
            await asyncio.sleep(RETRY_INTERVAL)

    async def read_states(self, structure: PlantStructure) -> PanelState:
        """Read panel state: sectors, inputs, alarms, tampers, faults."""
        async with self._logged_in():
            if self._open:
                return await self._read_open(structure)
            ready = await self._wait_ready(self._session_duration)
            return await self._read_states(structure, ready)

    # --- Session management ---

    async def open_session(self) -> None:
        """Log in and keep the session open. Other clients are locked out."""
        async with self._lock:
            if self._open:
                return
            await self._login()
            self._open = True
            try:
                await self._wait_ready(self._settle)
            except BaseException:
                self._open = False
                await self._logout()
                raise

    async def read_open_states(self, structure: PlantStructure) -> PanelState:
        """Read panel state from an open session."""
        async with self._lock:
            if not self._open:
                raise SessionLost("no open session")
            try:
                return await self._read_open(structure)
            except SessionLost:
                self._open = False
                raise

    async def keep_alive(self) -> None:
        """Reset the module's 120s idle timer."""
        async with self._lock:
            if not self._open:
                raise SessionLost("no open session")
            try:
                await self._get_data(CGI_REFRESH)
            except SessionLost:
                self._open = False
                raise

    async def close_session(self) -> None:
        """Release the open session. Safe to call at any time."""
        async with self._lock:
            if not self._open:
                return
            self._open = False
            await self._logout()

    # --- Access level elevation ---

    async def _raise_level(self, code: str) -> int:
        payload = await self._request("POST", CGI_ACCESS, {"code": code}, as_json=True)
        level = (payload.get("data") or {}).get("authlevel", -1)
        if payload.get("result") == "ACK" and isinstance(level, int) and level >= LEVEL_CODE:
            return level
        info = payload.get("info") or {}
        locked_for = info.get("time") if info.get("state") == "INHIBIT" else None
        msg = "user code refused"
        if locked_for:
            msg += f", locked for {locked_for}s"
        raise InvalidCode(
            msg, locked_for if isinstance(locked_for, int) else None
        )

    async def with_code(
        self, code: str, operation: Callable[[], Awaitable], level: int = LEVEL_CODE
    ):
        """Execute operation at elevated access level, then logout."""
        async with self._lock:
            if not self._open:
                await self._login()
            raised = True
            try:
                got = await self._raise_level(code)
                if got < level:
                    raise AccessDenied(f"code accepted at level {got}, {level} needed")
                return await operation()
            except InvalidCode:
                raised = False
                raise
            except SessionLost:
                self._open = False
                raise
            finally:
                if raised or not self._open:
                    self._open = False
                    await self._logout()

    # --- Commands requiring code ---

    async def _command(self, code: str, path: str, key: str, numbers: Iterable[int]) -> None:
        body = {key: sorted({int(n) for n in numbers})}
        if not body[key]:
            raise ValueError(f"nothing to send")

        async def operation() -> None:
            payload = await self._request("POST", path, body, as_json=True)
            if payload.get("result") != "ACK":
                raise CommandRefused(f"{path}: {payload.get('result')}")

        await self.with_code(code, operation)

    async def arm(self, code: str, sectors: Iterable[int]) -> None:
        """Arm sectors. Panel responds in about 1.5s."""
        await self._command(code, CGI_ACTIVATE, "zone", sectors)

    async def disarm(self, code: str, sectors: Iterable[int]) -> None:
        """Disarm sectors."""
        await self._command(code, CGI_DEACTIVATE, "zone", sectors)

    async def exclude(self, code: str, inputs: Iterable[int]) -> None:
        """Isolate inputs until include() or keypad brings them back."""
        await self._command(code, CGI_EXCLUDE, "sensor", inputs)

    async def include(self, code: str, inputs: Iterable[int]) -> None:
        """Bring isolated inputs back."""
        await self._command(code, CGI_INCLUDE, "sensor", inputs)

    # --- Clock ---

    async def _get_clock(self) -> datetime:
        from .models import parse_panel_time
        clock = parse_panel_time(await self._get_data(CGI_GET_CLOCK))
        if clock is None:
            raise ElkronLocalError("getctime.cgi: no valid date")
        return clock

    async def read_clock(self, code: str) -> datetime:
        """Read the panel clock (naive datetime, panel's local time)."""
        return await self.with_code(code, self._get_clock)

    async def set_clock(self, code: str, when: datetime) -> datetime:
        """Set the panel clock; returns it read back."""
        build_clock_body(when)
        started = time.monotonic()

        async def write() -> datetime:
            now = when + timedelta(seconds=time.monotonic() - started)
            payload = await self._request("POST", CGI_SET_CLOCK, build_clock_body(now), as_json=True)
            if payload.get("result") != "ACK":
                raise ElkronLocalError(f"setctime.cgi: {payload.get('result')}")
            return now

        async def operation() -> datetime:
            written = await write()
            clock = await self._get_clock()
            if abs(clock - written) > CLOCK_RECHECK:
                _LOGGER.debug("Panel clock drifted after write, writing again")
                await write()
                clock = await self._get_clock()
            return clock

        return await self.with_code(code, operation)

    # --- History ---

    async def read_history(
        self, code: str, period: int
    ) -> tuple[datetime, tuple[HistoryEntry, ...]]:
        """Read panel clock and event history for the last N days.

        Args:
            code: User code.
            period: Days (1, 7, 30, 90, or 365).
        """
        if period not in HISTORY_PERIODS:
            raise ValueError(f"period must be one of {HISTORY_PERIODS}")

        async def _keep_refreshing() -> None:
            while True:
                await asyncio.sleep(HISTORY_REFRESH_EVERY)
                with suppress(ElkronLocalError):
                    await self._request("GET", CGI_REFRESH)

        async def operation() -> tuple[datetime, tuple[HistoryEntry, ...]]:
            clock = await self._get_clock()
            refresher = asyncio.ensure_future(_keep_refreshing())
            try:
                payload = await self._request(
                    "POST", CGI_GET_HISTORY,
                    {"event": 0, "period": period},
                    as_json=True, wait=HISTORY_TIMEOUT,
                )
            finally:
                refresher.cancel()
                with suppress(asyncio.CancelledError):
                    await refresher
            if payload.get("result") != "ACK":
                raise ElkronLocalError(f"gethistory.cgi: {payload.get('result')}")
            return clock, parse_history(payload.get("data"))

        return await self.with_code(code, operation)

    # --- Enables (master code required) ---

    async def _section(self, sid: int) -> None:
        payload = await self._request("POST", CGI_SECTION, {"sid": sid}, as_json=True)
        if payload.get("result") != "ACK":
            raise ElkronLocalError(f"section.cgi {sid}: {payload.get('result')}")

    async def _on_enables_page(self, operation: Callable[[], Awaitable]):
        await self._section(1)
        try:
            return await operation()
        finally:
            with suppress(ElkronLocalError):
                await self._section(0)

    async def _get_enables(self) -> Enables:
        return parse_enables(await self._get_data(CGI_GET_ENABLE))

    async def read_enables(self, code: str) -> Enables:
        """Read keys, user codes, remote access and remote disarm (master code)."""
        return await self.with_code(
            code, lambda: self._on_enables_page(self._get_enables), LEVEL_MASTER
        )

    async def set_enables(
        self,
        code: str,
        *,
        enable_keys: Iterable[int] = (),
        disable_keys: Iterable[int] = (),
        enable_users: Iterable[int] = (),
        disable_users: Iterable[int] = (),
        remote_disarm: bool | None = None,
        technician: bool = False,
    ) -> Enables:
        """Enable/disable keys and users; returns enables read back (master code)."""
        enable = {
            "general": ([ENABLE_TECHNICIAN] if technician else [])
            + ([ENABLE_REMOTE_DISARM] if remote_disarm is True else []),
            "users": sorted({int(n) for n in enable_users}),
            "keys": sorted({int(n) for n in enable_keys}),
        }
        disable = {
            "general": [ENABLE_REMOTE_DISARM] if remote_disarm is False else [],
            "users": sorted({int(n) for n in disable_users}),
            "keys": sorted({int(n) for n in disable_keys}),
        }
        if not any(enable.values()) and not any(disable.values()):
            raise ValueError("nothing to enable or disable")

        async def operation() -> Enables:
            current = await self._get_enables()
            known_keys = {k.number for k in current.keys}
            known_users = {u.number for u in current.users}
            bad_keys = set(enable["keys"] + disable["keys"]) - known_keys
            bad_users = set(enable["users"] + disable["users"]) - known_users
            if bad_keys or bad_users:
                raise ValueError(f"unknown keys {sorted(bad_keys)}, users {sorted(bad_users)}")
            for path, body in ((CGI_SET_ENABLE, enable), (CGI_CLEAR_ENABLE, disable)):
                if any(body.values()):
                    payload = await self._request("POST", path, body, as_json=True)
                    if payload.get("result") != "ACK":
                        raise CommandRefused(f"{path}: {payload.get('result')}")
            return await self._get_enables()

        return await self.with_code(
            code, lambda: self._on_enables_page(operation), LEVEL_MASTER
        )

    # --- Contacts (master code required) ---

    async def _get_contacts(self) -> tuple[Contact, ...]:
        return parse_contacts(await self._get_data(CGI_GET_CONTACTS))

    async def read_contacts(self, code: str) -> tuple[Contact, ...]:
        """Read notification contacts (master code required)."""
        return await self.with_code(code, self._get_contacts, LEVEL_MASTER)

    async def _set_contact(self, mode: int, data: dict) -> None:
        payload = await self._request(
            "POST", CGI_SET_CONTACTS, {"mode": mode, "data": data}, as_json=True
        )
        if payload.get("result") != "ACK":
            raise CommandRefused(f"setcontacts.cgi: {payload.get('result')}")

    async def edit_contact(self, code: str, kind: str, number: int, address: str) -> Contact:
        """Change contact address; returns it read back (master code)."""
        value = clean_address(kind, address)

        def _find(contacts: tuple[Contact, ...]) -> Contact:
            for c in contacts:
                if c.kind == kind and c.number == number:
                    return c
            raise ElkronLocalError(f"no {kind} contact {number}")

        async def operation() -> Contact:
            contact = _find(await self._get_contacts())
            await self._set_contact(0, {**contact.raw, "data": value})
            after = _find(await self._get_contacts())
            if not after.same_address(value):
                raise CommandRefused("contact not changed")
            return after

        return await self.with_code(code, operation, LEVEL_MASTER)

    async def delete_contact(self, code: str, kind: str, number: int, address: str) -> Contact:
        """Delete a contact (master code). Panel keeps no copy."""

        def _find(contacts: tuple[Contact, ...]) -> Contact:
            for c in contacts:
                if c.kind == kind and c.number == number:
                    return c
            raise ElkronLocalError(f"no {kind} contact {number}")

        async def operation() -> Contact:
            contact = _find(await self._get_contacts())
            if not contact.same_address(address):
                raise ElkronLocalError(f"{kind} contact {number} has different address")
            await self._set_contact(-1, contact.raw)
            remaining = await self._get_contacts()
            for c in remaining:
                if c.kind == kind and c.number == number:
                    raise CommandRefused("contact not deleted")
            return contact

        return await self.with_code(code, operation, LEVEL_MASTER)

    # --- Connection test (no code needed) ---

    async def test_connection(self) -> ConnectionTest:
        """Test internet, VPN, and email delivery. No code needed."""
        async with self._logged_in():
            payload = await self._request(
                "POST", CGI_CONCHECK, {}, as_json=True, wait=CONNECTION_TEST_TIMEOUT
            )
        if payload.get("result") != "ACK":
            raise ElkronLocalError(f"concheck.cgi: {payload.get('result')}")
        return parse_connection_test(payload.get("data"))
