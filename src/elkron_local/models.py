"""Data models for IT500WEB CGI protocol.

Pure dataclasses and parsing functions for the JSON responses from
IT500WEB module endpoints: plantstructure.cgi, globalstates.cgi,
detailedstates.cgi, getbreakings.cgi, getfailures.cgi, getctime.cgi,
gethistory.cgi, getenable.cgi, getcontacts.cgi, concheck.cgi.

Protocol details consolidated from three independent implementations:
- stefanodr/ha-elkron-mp500
- giorgioparri/ha-elkron-it500web
- aripiz/ha-elkron-mp500
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum
from typing import Literal

ArmedMode = Literal["disarmed", "partial", "full"]


class EventCategory(IntEnum):
    FAULT = 0
    TAMPER = 1
    ALARM = 2
    INFO = 3


class DeviceType(IntEnum):
    CONTROL_UNIT = 0
    INPUT = 1


# --- Plant structure ---


@dataclass(frozen=True, slots=True)
class Input:
    """An input (sensor/zone) from plantstructure.cgi cfgsensor."""

    number: int
    name: str
    sectors: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Sector:
    """A sector (partition) from plantstructure.cgi cfgzone."""

    number: int
    name: str


@dataclass(frozen=True, slots=True)
class PlantStructure:
    """Panel plant configuration from plantstructure.cgi."""

    inputs: dict[int, Input]
    sectors: dict[int, Sector]
    excludable: frozenset[int] | None = None


def parse_structure(data: dict) -> PlantStructure:
    """Parse the 'data' object of plantstructure.cgi."""
    inputs = {
        int(item["NID"]): Input(
            number=int(item["NID"]),
            name=str(item.get("NAME", "")).strip(),
            sectors=tuple(int(pid) for pid in item.get("PID", [])),
        )
        for item in data.get("cfgsensor", [])
    }
    sectors = {
        int(item["NID"]): Sector(
            number=int(item["NID"]),
            name=str(item.get("NAME", "")).strip(),
        )
        for item in data.get("cfgzone", [])
    }
    exsensor = data.get("exsensor")
    excludable = (
        frozenset(int(item["NID"]) for item in exsensor)
        if isinstance(exsensor, list)
        else None
    )
    return PlantStructure(inputs=inputs, sectors=sectors, excludable=excludable)


# --- Panel state ---


@dataclass(frozen=True, slots=True)
class InputState:
    """State of a single input from detailedstates.cgi sensorstate."""

    open: bool = False
    alarm: bool = False
    excluded: bool = False
    tamper: bool = False


INPUT_REST = InputState()


@dataclass(frozen=True, slots=True)
class PanelEvent:
    """One entry from getbreakings.cgi (alarm/tamper) or getfailures.cgi (fault)."""

    category: int
    device_type: int
    device: int
    name: str
    description: str
    panel_time: datetime | None

    @property
    def key(self) -> tuple:
        return (self.category, self.device_type, self.device, self.panel_time)


@dataclass(frozen=True, slots=True)
class PanelState:
    """Full panel state from globalstates.cgi + detailedstates.cgi."""

    armed_level: int
    alarm: bool
    fault: bool
    any_open: bool
    any_excluded: bool
    armed_sectors: frozenset[int]
    inputs: dict[int, InputState]
    alarms: tuple[PanelEvent, ...] = field(default=())
    tampers: tuple[PanelEvent, ...] = field(default=())
    faults: tuple[PanelEvent, ...] = field(default=())


# --- Identity ---


@dataclass(frozen=True, slots=True)
class Identity:
    """Module identification from /sys/info.cgi + /sys/netinfo.cgi."""

    mac: str
    model: str
    firmware: str
    backend: str


# --- Parsing functions ---

MIN_CLOCK_YEAR = 2010
MAX_CLOCK_YEAR = 2099


def parse_panel_time(date: dict | None) -> datetime | None:
    """Parse a {DAY, MT, YR, HR, MIN, SEC} panel time object."""
    if not date:
        return None
    try:
        return datetime(
            2000 + int(date["YR"]),
            int(date["MT"]),
            int(date["DAY"]),
            int(date["HR"]),
            int(date["MIN"]),
            int(date["SEC"]),
        )
    except (KeyError, TypeError, ValueError):
        return None


def build_clock_body(when: datetime) -> dict:
    """Build the body for setctime.cgi."""
    if not MIN_CLOCK_YEAR <= when.year <= MAX_CLOCK_YEAR:
        raise ValueError(f"panel clock takes years {MIN_CLOCK_YEAR}-{MAX_CLOCK_YEAR}")
    return {
        "DAY": when.day,
        "MT": when.month,
        "YR": when.year % 100,
        "HR": when.hour,
        "MIN": when.minute,
        "SEC": when.second,
    }


def parse_events(data: list | None) -> tuple[PanelEvent, ...]:
    """Parse the 'data' list of getbreakings.cgi or getfailures.cgi."""
    return tuple(
        PanelEvent(
            category=int(item.get("CAT", 0)),
            device_type=int(item.get("DT", 0)),
            device=int(item.get("ID", 0)),
            name=str(item.get("NAME", "")).strip(),
            description=str(item.get("CODE", "")).strip(),
            panel_time=parse_panel_time(item.get("DATE")),
        )
        for item in data or []
    )


def parse_states(
    global_data: dict,
    detailed_data: dict | None,
    structure: PlantStructure,
    breakings: list | None = None,
    failures: list | None = None,
) -> PanelState:
    """Parse combined globalstates + detailedstates + breakings + failures."""
    if not detailed_data:
        raise ValueError("detailedstates.cgi returned no data")

    events = parse_events(breakings)
    alarms = tuple(e for e in events if e.category == EventCategory.ALARM)
    tampers = tuple(e for e in events if e.category == EventCategory.TAMPER)
    alarm_inputs = {e.device for e in alarms if e.device_type == DeviceType.INPUT}
    tamper_inputs = {e.device for e in tampers if e.device_type == DeviceType.INPUT}

    inputs: dict[int, InputState] = dict.fromkeys(structure.inputs, INPUT_REST)
    for item in detailed_data.get("sensorstate", []):
        number = int(item["ID"])
        if number in inputs:
            flagged = bool(item.get("A"))
            inputs[number] = InputState(
                open=bool(item.get("O")),
                alarm=flagged if breakings is None else number in alarm_inputs,
                excluded=bool(item.get("X")),
                tamper=breakings is not None and number in tamper_inputs,
            )

    return PanelState(
        armed_level=int(global_data.get("I", 0)),
        alarm=bool(global_data.get("A")),
        fault=bool(global_data.get("F")),
        any_open=bool(global_data.get("O")),
        any_excluded=bool(global_data.get("X")),
        armed_sectors=frozenset(int(z) for z in detailed_data.get("activezone", [])),
        inputs=inputs,
        alarms=alarms,
        tampers=tampers,
        faults=parse_events(failures),
    )


def armed_mode(state: PanelState, structure: PlantStructure) -> ArmedMode:
    """Determine armed mode: disarmed, partial, or full."""
    armed = state.armed_sectors & set(structure.sectors)
    if not armed:
        return "disarmed"
    return "full" if armed == set(structure.sectors) else "partial"


# --- History ---


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    """One entry from gethistory.cgi."""

    panel_time: datetime | None
    description: str
    category: int
    device_type: int
    device: int
    name: str
    user: str
    source: str
    sectors: tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "panel_time": self.panel_time.isoformat() if self.panel_time else None,
            "description": self.description,
            "category": self.category,
            "device_type": self.device_type,
            "device": self.device,
            "name": self.name,
            "user": self.user,
            "source": self.source,
            "sectors": list(self.sectors),
        }


def parse_history(data: list | None) -> tuple[HistoryEntry, ...]:
    """Parse the 'data' list of gethistory.cgi."""
    entries = []
    for item in data or []:
        source = item.get("FROM") or {}
        entries.append(
            HistoryEntry(
                panel_time=parse_panel_time(item.get("DATE")),
                description=str(item.get("CODE", "")).strip(),
                category=int(item.get("CAT", 0)),
                device_type=int(item.get("DT", 0)),
                device=int(item.get("ID", 0)),
                name=str(item.get("NAME", "")).strip(),
                user=str(item.get("USER", "")).strip(),
                source=str(source.get("NAME", "")).strip() if isinstance(source, dict) else "",
                sectors=tuple(str(z).strip() for z in item.get("ZONE") or []),
            )
        )
    return tuple(entries)


# --- Enable items ---


@dataclass(frozen=True, slots=True)
class Enable:
    """A key or user code from getenable.cgi."""

    number: int
    name: str
    enabled: bool


@dataclass(frozen=True, slots=True)
class Enables:
    """Full enables state from getenable.cgi."""

    keys: tuple[Enable, ...]
    users: tuple[Enable, ...]
    remote_access: bool
    remote_disarm: bool

    def as_dict(self) -> dict:
        return {
            "keys": [{"number": k.number, "name": k.name, "enabled": k.enabled} for k in self.keys],
            "users": [{"number": u.number, "name": u.name, "enabled": u.enabled} for u in self.users],
            "remote_access": self.remote_access,
            "remote_disarm": self.remote_disarm,
        }


def _parse_enable_items(items: list | None) -> tuple[Enable, ...]:
    out = []
    for item in items or []:
        name = str(item.get("NAME", "")).strip()
        out.append(
            Enable(
                number=int(item.get("ID", 0)),
                name="" if name == "..." else name,
                enabled=bool(item.get("ON")),
            )
        )
    return tuple(sorted(out, key=lambda e: e.number))


ENABLE_TECHNICIAN = "locsupp"
ENABLE_REMOTE_ACCESS = "remsupp"
ENABLE_REMOTE_DISARM = "remswoff"


def parse_enables(data: dict | None) -> Enables:
    """Parse getenable.cgi response."""
    data = data or {}
    return Enables(
        keys=_parse_enable_items(data.get("keys")),
        users=_parse_enable_items(data.get("users")),
        remote_access=bool(data.get(ENABLE_REMOTE_ACCESS)),
        remote_disarm=bool(data.get(ENABLE_REMOTE_DISARM)),
    )


# --- Contacts ---

EMAIL_PATTERN = re.compile(
    r"^[0-9a-zA-Z][-._a-zA-Z0-9]*@(?:[0-9a-zA-Z][-_0-9a-zA-Z]*\.)+[a-zA-Z]{2,4}$"
)
EMAIL_MAX_LENGTH = 254
PHONE_PATTERN = re.compile(r"^\+?[0-9]{1,27}$")


def _contact_kind(type_code: int) -> str:
    if type_code == 1:
        return "email"
    if type_code == 4:
        return "voice"
    return "sms"


@dataclass(frozen=True, slots=True)
class Contact:
    """One entry from getcontacts.cgi."""

    kind: str
    type_code: int
    number: int
    address: str
    events: tuple[str, ...]
    sectors: tuple[int, ...]
    raw: dict = field(compare=False, repr=False)

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "type": self.type_code,
            "number": self.number,
            "address": self.address,
            "events": list(self.events),
            "sectors": list(self.sectors),
        }

    def same_address(self, address: str) -> bool:
        if self.kind == "email":
            return self.address.strip().lower() == address.strip().lower()
        return self.address.replace(" ", "") == address.replace(" ", "")


def parse_contacts(data: list | None) -> tuple[Contact, ...]:
    """Parse getcontacts.cgi response."""
    contacts = []
    for item in data or []:
        type_code = int(item.get("type", 0))
        contacts.append(
            Contact(
                kind=_contact_kind(type_code),
                type_code=type_code,
                number=int(item.get("id", 0)),
                address=str(item.get("data", "")),
                events=tuple(str(e).strip() for e in item.get("event") or []),
                sectors=tuple(int(z) for z in item.get("zone") or []),
                raw=dict(item),
            )
        )
    return tuple(contacts)


def clean_address(kind: str, address: str) -> str:
    """Validate and clean a contact address."""
    value = address.replace("<", "").replace(">", "").strip()
    if kind == "email":
        if len(value) > EMAIL_MAX_LENGTH or not EMAIL_PATTERN.match(value):
            raise ValueError("not a valid email address")
        return value
    value = value.replace(" ", "")
    if not PHONE_PATTERN.match(value):
        raise ValueError("not a valid phone number")
    return value


# --- Connection test ---


@dataclass(frozen=True, slots=True)
class ConnectionTest:
    """Connection test results from concheck.cgi."""

    internet: bool
    vpn: bool
    emails: tuple[tuple[str, bool], ...]

    def as_dict(self) -> dict:
        return {
            "internet": self.internet,
            "vpn": self.vpn,
            "emails": [{"address": a, "sent": s} for a, s in self.emails],
        }


def parse_connection_test(data: dict | None) -> ConnectionTest:
    """Parse concheck.cgi response."""
    data = data or {}
    return ConnectionTest(
        internet=bool((data.get("checkWAN") or {}).get("result")),
        vpn=bool((data.get("checkVPN") or {}).get("result")),
        emails=tuple(
            (str(item.get("info", "")), bool(item.get("result")))
            for item in data.get("checkSMPT") or []
            if isinstance(item, dict)
        ),
    )
