"""Tests for elkron_local.models — data models and parsing functions."""

from datetime import datetime

import pytest

from elkron_local.models import (
    ArmedMode,
    ConnectionTest,
    Contact,
    DeviceType,
    Enable,
    Enables,
    EventCategory,
    HistoryEntry,
    Identity,
    Input,
    InputState,
    INPUT_REST,
    PanelEvent,
    PanelState,
    PlantStructure,
    Sector,
    armed_mode,
    build_clock_body,
    clean_address,
    parse_connection_test,
    parse_contacts,
    parse_enables,
    parse_events,
    parse_history,
    parse_panel_time,
    parse_states,
    parse_structure,
)


# --- Enums ---

class TestEnums:
    def test_event_category_values(self):
        assert EventCategory.FAULT == 0
        assert EventCategory.TAMPER == 1
        assert EventCategory.ALARM == 2
        assert EventCategory.INFO == 3

    def test_device_type_values(self):
        assert DeviceType.CONTROL_UNIT == 0
        assert DeviceType.INPUT == 1


# --- Plant structure ---

class TestParseStructure:
    def test_basic_structure(self):
        data = {
            "cfgsensor": [
                {"NID": 1, "NAME": "Front door", "PID": [1, 2]},
                {"NID": 2, "NAME": "Window  ", "PID": [1]},
            ],
            "cfgzone": [
                {"NID": 1, "NAME": "Day"},
                {"NID": 2, "NAME": "Night"},
            ],
        }
        s = parse_structure(data)
        assert len(s.inputs) == 2
        assert len(s.sectors) == 2
        assert s.inputs[1].name == "Front door"
        assert s.inputs[1].sectors == (1, 2)
        assert s.inputs[2].name == "Window"
        assert s.inputs[2].sectors == (1,)
        assert s.sectors[1].name == "Day"
        assert s.sectors[2].name == "Night"
        assert s.excludable is None

    def test_empty_structure(self):
        s = parse_structure({})
        assert s.inputs == {}
        assert s.sectors == {}
        assert s.excludable is None

    def test_excludable_inputs(self):
        data = {
            "cfgsensor": [{"NID": 1, "NAME": "x", "PID": [1]}],
            "cfgzone": [{"NID": 1, "NAME": "z"}],
            "exsensor": [{"NID": 1}],
        }
        s = parse_structure(data)
        assert s.excludable == frozenset({1})

    def test_name_stripping(self):
        data = {
            "cfgsensor": [{"NID": 1, "NAME": "  Sensor 1  ", "PID": []}],
            "cfgzone": [{"NID": 1, "NAME": " Zone 1 "}],
        }
        s = parse_structure(data)
        assert s.inputs[1].name == "Sensor 1"
        assert s.sectors[1].name == "Zone 1"

    def test_missing_name(self):
        data = {
            "cfgsensor": [{"NID": 1, "PID": []}],
            "cfgzone": [{"NID": 1}],
        }
        s = parse_structure(data)
        assert s.inputs[1].name == ""
        assert s.sectors[1].name == ""


# --- Panel time ---

class TestParsePanelTime:
    def test_valid_time(self):
        dt = parse_panel_time({"DAY": 15, "MT": 6, "YR": 24, "HR": 14, "MIN": 30, "SEC": 0})
        assert dt == datetime(2024, 6, 15, 14, 30, 0)

    def test_none_input(self):
        assert parse_panel_time(None) is None

    def test_empty_dict(self):
        assert parse_panel_time({}) is None

    def test_missing_field(self):
        assert parse_panel_time({"DAY": 1, "MT": 1}) is None

    def test_invalid_value(self):
        assert parse_panel_time({"DAY": 32, "MT": 1, "YR": 24, "HR": 0, "MIN": 0, "SEC": 0}) is None


# --- Clock body ---

class TestBuildClockBody:
    def test_basic(self):
        body = build_clock_body(datetime(2024, 12, 25, 10, 30, 45))
        assert body == {"DAY": 25, "MT": 12, "YR": 24, "HR": 10, "MIN": 30, "SEC": 45}

    def test_year_2000(self):
        body = build_clock_body(datetime(2010, 1, 1, 0, 0, 0))
        assert body["YR"] == 10

    def test_year_too_low(self):
        with pytest.raises(ValueError):
            build_clock_body(datetime(2009, 1, 1, 0, 0, 0))

    def test_year_too_high(self):
        with pytest.raises(ValueError):
            build_clock_body(datetime(2100, 1, 1, 0, 0, 0))


# --- Parse events ---

class TestParseEvents:
    def test_basic_events(self):
        data = [
            {
                "CAT": 2, "DT": 1, "ID": 5, "NAME": "Sensor 5",
                "CODE": "Alarm",
                "DATE": {"DAY": 1, "MT": 1, "YR": 27, "HR": 12, "MIN": 0, "SEC": 0},
            },
        ]
        events = parse_events(data)
        assert len(events) == 1
        assert events[0].category == 2
        assert events[0].device_type == 1
        assert events[0].device == 5
        assert events[0].name == "Sensor 5"
        assert events[0].description == "Alarm"
        assert events[0].panel_time == datetime(2027, 1, 1, 12, 0, 0)

    def test_none_data(self):
        assert parse_events(None) == ()

    def test_empty_list(self):
        assert parse_events([]) == ()

    def test_missing_fields(self):
        events = parse_events([{}])
        assert len(events) == 1
        assert events[0].category == 0
        assert events[0].device == 0
        assert events[0].name == ""
        assert events[0].panel_time is None


# --- Parse states ---

class TestParseStates:
    def _structure(self):
        return PlantStructure(
            inputs={
                1: Input(1, "Door", (1,)),
                2: Input(2, "Window", (1, 2)),
                3: Input(3, "Motion", (2,)),
            },
            sectors={
                1: Sector(1, "Day"),
                2: Sector(2, "Night"),
            },
        )

    def test_basic_states(self):
        global_data = {"I": 2, "A": False, "F": False, "O": True, "X": False}
        detailed = {
            "sensorstate": [
                {"ID": 1, "O": True},
                {"ID": 2, "A": True},
            ],
            "activezone": [1, 2],
        }
        state = parse_states(global_data, detailed, self._structure())
        assert state.armed_level == 2
        assert state.alarm is False
        assert state.any_open is True
        assert state.armed_sectors == frozenset({1, 2})
        assert state.inputs[1].open is True
        assert state.inputs[1].alarm is False
        assert state.inputs[2].alarm is True
        assert state.inputs[3] == INPUT_REST

    def test_no_detailed_data(self):
        with pytest.raises(ValueError, match="no data"):
            parse_states({"I": 0}, None, self._structure())

    def test_with_breakings(self):
        global_data = {"I": 0, "A": True, "F": False, "O": False, "X": False}
        detailed = {"sensorstate": [{"ID": 1, "A": True}], "activezone": []}
        breakings = [{"CAT": 2, "DT": 1, "ID": 1, "NAME": "Door", "CODE": "Alarm"}]
        state = parse_states(global_data, detailed, self._structure(), breakings=breakings)
        assert state.inputs[1].alarm is True
        assert len(state.alarms) == 1
        assert state.alarms[0].device == 1

    def test_with_tampers(self):
        global_data = {"I": 0, "A": True, "F": False, "O": False, "X": False}
        detailed = {"sensorstate": [{"ID": 2, "A": True}], "activezone": []}
        breakings = [{"CAT": 1, "DT": 1, "ID": 2, "NAME": "Win", "CODE": "Tamper"}]
        state = parse_states(global_data, detailed, self._structure(), breakings=breakings)
        assert state.inputs[2].tamper is True
        assert state.inputs[2].alarm is False
        assert len(state.tampers) == 1

    def test_with_faults(self):
        global_data = {"I": 0, "A": False, "F": True, "O": False, "X": False}
        detailed = {"sensorstate": [], "activezone": []}
        failures = [{"CAT": 0, "DT": 0, "ID": 0, "NAME": "CU", "CODE": "Battery"}]
        state = parse_states(
            global_data, detailed, self._structure(), failures=failures
        )
        assert state.fault is True
        assert len(state.faults) == 1

    def test_excluded_input(self):
        global_data = {"I": 0, "A": False, "F": False, "O": False, "X": True}
        detailed = {"sensorstate": [{"ID": 3, "X": True}], "activezone": []}
        state = parse_states(global_data, detailed, self._structure())
        assert state.any_excluded is True
        assert state.inputs[3].excluded is True

    def test_unknown_input_ignored(self):
        global_data = {"I": 0, "A": False, "F": False, "O": False, "X": False}
        detailed = {"sensorstate": [{"ID": 999, "O": True}], "activezone": []}
        state = parse_states(global_data, detailed, self._structure())
        assert 999 not in state.inputs


# --- Armed mode ---

class TestArmedMode:
    def _structure(self):
        return PlantStructure(
            inputs={},
            sectors={1: Sector(1, "A"), 2: Sector(2, "B")},
        )

    def test_disarmed(self):
        state = PanelState(0, False, False, False, False, frozenset(), {})
        assert armed_mode(state, self._structure()) == "disarmed"

    def test_full(self):
        state = PanelState(2, False, False, False, False, frozenset({1, 2}), {})
        assert armed_mode(state, self._structure()) == "full"

    def test_partial(self):
        state = PanelState(1, False, False, False, False, frozenset({1}), {})
        assert armed_mode(state, self._structure()) == "partial"


# --- History ---

class TestParseHistory:
    def test_basic_history(self):
        data = [
            {
                "DATE": {"DAY": 1, "MT": 1, "YR": 27, "HR": 10, "MIN": 0, "SEC": 0},
                "CODE": "Arm ",
                "CAT": 3,
                "DT": 0,
                "ID": 0,
                "NAME": " User 1 ",
                "USER": "Admin",
                "FROM": {"NAME": "Keypad 1"},
                "ZONE": ["Day", "Night"],
            },
        ]
        entries = parse_history(data)
        assert len(entries) == 1
        e = entries[0]
        assert e.panel_time == datetime(2027, 1, 1, 10, 0, 0)
        assert e.description == "Arm"
        assert e.category == 3
        assert e.name == "User 1"
        assert e.user == "Admin"
        assert e.source == "Keypad 1"
        assert e.sectors == ("Day", "Night")

    def test_none_data(self):
        assert parse_history(None) == ()

    def test_empty_from(self):
        entries = parse_history([{"CODE": "test"}])
        assert entries[0].source == ""

    def test_as_dict(self):
        e = HistoryEntry(
            datetime(2027, 1, 1), "Arm", 3, 0, 0, "User 1", "Admin", "Keypad", ("Day",)
        )
        d = e.as_dict()
        assert d["panel_time"] == "2027-01-01T00:00:00"
        assert d["sectors"] == ["Day"]

    def test_as_dict_none_time(self):
        e = HistoryEntry(None, "x", 0, 0, 0, "", "", "", ())
        assert e.as_dict()["panel_time"] is None


# --- Enables ---

class TestParseEnables:
    def test_basic_enables(self):
        data = {
            "keys": [
                {"ID": 1, "NAME": "Key1", "ON": True},
                {"ID": 2, "NAME": "...", "ON": False},
            ],
            "users": [
                {"ID": 2, "NAME": "Admin", "ON": True},
            ],
            "remsupp": True,
            "remswoff": False,
        }
        e = parse_enables(data)
        assert len(e.keys) == 2
        assert e.keys[0].number == 1
        assert e.keys[0].name == "Key1"
        assert e.keys[0].enabled is True
        assert e.keys[1].name == ""
        assert e.keys[1].enabled is False
        assert len(e.users) == 1
        assert e.remote_access is True
        assert e.remote_disarm is False

    def test_none_data(self):
        e = parse_enables(None)
        assert e.keys == ()
        assert e.users == ()
        assert e.remote_access is False
        assert e.remote_disarm is False

    def test_sorted_by_number(self):
        data = {"keys": [{"ID": 3, "NAME": "C", "ON": True}, {"ID": 1, "NAME": "A", "ON": True}]}
        e = parse_enables(data)
        assert e.keys[0].number == 1
        assert e.keys[1].number == 3

    def test_as_dict(self):
        e = Enables(
            keys=(Enable(1, "K1", True),),
            users=(Enable(2, "U2", False),),
            remote_access=True,
            remote_disarm=False,
        )
        d = e.as_dict()
        assert d["keys"] == [{"number": 1, "name": "K1", "enabled": True}]
        assert d["users"] == [{"number": 2, "name": "U2", "enabled": False}]
        assert d["remote_access"] is True
        assert d["remote_disarm"] is False


# --- Contacts ---

class TestParseContacts:
    def test_basic_contacts(self):
        data = [
            {
                "type": 1, "id": 1, "data": "test@example.com",
                "event": ["Alarm", "Tamper"],
                "zone": [1, 2],
            },
            {
                "type": 4, "id": 1, "data": "+39123456789",
                "event": ["Alarm"],
                "zone": [1],
            },
            {
                "type": 2, "id": 1, "data": "+39987654321",
                "event": [],
                "zone": [],
            },
        ]
        contacts = parse_contacts(data)
        assert len(contacts) == 3
        assert contacts[0].kind == "email"
        assert contacts[0].address == "test@example.com"
        assert contacts[0].events == ("Alarm", "Tamper")
        assert contacts[0].sectors == (1, 2)
        assert contacts[1].kind == "voice"
        assert contacts[2].kind == "sms"

    def test_none_data(self):
        assert parse_contacts(None) == ()

    def test_same_address_email(self):
        c = Contact("email", 1, 1, "Test@Example.Com", (), (), {})
        assert c.same_address("test@example.com") is True
        assert c.same_address("other@example.com") is False

    def test_same_address_phone(self):
        c = Contact("sms", 2, 1, "+39 123 456", (), (), {})
        assert c.same_address("+39123456") is True

    def test_as_dict(self):
        c = Contact("email", 1, 1, "x@y.com", ("Alarm",), (1,), {"raw": True})
        d = c.as_dict()
        assert d["kind"] == "email"
        assert d["number"] == 1
        assert d["events"] == ["Alarm"]
        assert d["sectors"] == [1]
        assert "raw" not in d


# --- Clean address ---

class TestCleanAddress:
    def test_valid_email(self):
        assert clean_address("email", "test@example.com") == "test@example.com"

    def test_invalid_email(self):
        with pytest.raises(ValueError, match="email"):
            clean_address("email", "not-an-email")

    def test_valid_phone(self):
        assert clean_address("sms", "+39 123 456") == "+39123456"

    def test_invalid_phone(self):
        with pytest.raises(ValueError, match="phone"):
            clean_address("sms", "abc")

    def test_strips_angle_brackets(self):
        assert clean_address("email", "<test@example.com>") == "test@example.com"


# --- Connection test ---

class TestParseConnectionTest:
    def test_basic(self):
        data = {
            "checkWAN": {"result": True},
            "checkVPN": {"result": False},
            "checkSMPT": [
                {"info": "test@x.com", "result": True},
                {"info": "fail@x.com", "result": False},
            ],
        }
        ct = parse_connection_test(data)
        assert ct.internet is True
        assert ct.vpn is False
        assert ct.emails == (("test@x.com", True), ("fail@x.com", False))

    def test_none_data(self):
        ct = parse_connection_test(None)
        assert ct.internet is False
        assert ct.vpn is False
        assert ct.emails == ()

    def test_as_dict(self):
        ct = ConnectionTest(True, False, (("a@b.com", True),))
        d = ct.as_dict()
        assert d["internet"] is True
        assert d["vpn"] is False
        assert d["emails"] == [{"address": "a@b.com", "sent": True}]


# --- InputState default ---

class TestInputState:
    def test_rest_state(self):
        assert INPUT_REST.open is False
        assert INPUT_REST.alarm is False
        assert INPUT_REST.excluded is False
        assert INPUT_REST.tamper is False

    def test_frozen(self):
        with pytest.raises(AttributeError):
            INPUT_REST.open = True


# --- PanelEvent key ---

class TestPanelEvent:
    def test_key(self):
        dt = datetime(2027, 1, 1, 12, 0, 0)
        e = PanelEvent(2, 1, 5, "Sensor", "Alarm", dt)
        assert e.key == (2, 1, 5, dt)

    def test_key_none_time(self):
        e = PanelEvent(0, 0, 0, "", "", None)
        assert e.key == (0, 0, 0, None)


# --- Identity ---

class TestIdentity:
    def test_identity(self):
        i = Identity(mac="aa:bb:cc:dd:ee:ff", model="IT500WEB", firmware="1.0.0", backend="v3")
        assert i.mac == "aa:bb:cc:dd:ee:ff"
        assert i.model == "IT500WEB"
