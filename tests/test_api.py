"""Tests for elkron_local.api — IT500WebClient HTTP interactions."""

import json

import pytest
import aiohttp
from aioresponses import aioresponses

from elkron_local.api import IT500WebClient, hash_password
from elkron_local.exceptions import (
    CommandRefused,
    ElkronLocalError,
    InvalidAuth,
    InvalidCode,
    NotReady,
    PanelBusy,
    SessionLost,
)
from elkron_local.models import PlantStructure, Input, Sector


HOST = "192.168.1.100"
BASE = f"http://{HOST}"
USER = "admin"
PWD_HASH = hash_password("test")


def make_client(session: aiohttp.ClientSession, **kwargs) -> IT500WebClient:
    return IT500WebClient(session, HOST, USER, PWD_HASH, **kwargs)


def _structure():
    return PlantStructure(
        inputs={
            1: Input(1, "Door", (1,)),
            2: Input(2, "Window", (1, 2)),
        },
        sectors={
            1: Sector(1, "Day"),
            2: Sector(2, "Night"),
        },
    )


class TestHashPassword:
    def test_double_md5(self):
        import hashlib
        pwd = "test123"
        expected = hashlib.md5(hashlib.md5(pwd.encode()).hexdigest().encode()).hexdigest()
        assert hash_password(pwd) == expected

    def test_deterministic(self):
        assert hash_password("abc") == hash_password("abc")

    def test_different_input(self):
        assert hash_password("a") != hash_password("b")

    def test_lowercase_hex(self):
        h = hash_password("test")
        assert h == h.lower()
        assert len(h) == 32


class TestReadIdentity:
    async def test_read_identity(self):
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
            client = make_client(session)
            with aioresponses() as m:
                # First call: read_identity calls _info() directly
                m.get(
                    f"{BASE}/sys/info.cgi",
                    payload={"data": {"cmodel": "IT500WEB", "cver": "2.0", "backend": "v3", "sesstate": -1}},
                    headers={"Set-Cookie": "TRACKID=abc123"},
                )
                # Second call: _logged_in -> _login -> _info
                m.get(
                    f"{BASE}/sys/info.cgi",
                    payload={"data": {"sesstate": -1}},
                    headers={"Set-Cookie": "TRACKID=abc123"},
                )
                m.post(
                    f"{BASE}/user/login.cgi",
                    payload={"result": "ACK"},
                )
                m.get(
                    f"{BASE}/sys/netinfo.cgi",
                    payload={"result": "ACK", "data": {"macadd": "AA:BB:CC:DD:EE:FF"}},
                )
                m.post(f"{BASE}/user/logout.cgi", payload={"result": "ACK"})

                identity = await client.read_identity()
                assert identity.model == "IT500WEB"
                assert identity.firmware == "2.0"
                assert identity.mac == "aa:bb:cc:dd:ee:ff"
                assert identity.backend == "v3"


class TestReadStructure:
    async def test_read_structure(self):
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
            client = make_client(session)
            with aioresponses() as m:
                m.get(
                    f"{BASE}/sys/info.cgi",
                    payload={"data": {"sesstate": -1}},
                    headers={"Set-Cookie": "TRACKID=abc"},
                )
                m.post(f"{BASE}/user/login.cgi", payload={"result": "ACK"})
                m.get(
                    f"{BASE}/spweco/plantstructure.cgi",
                    payload={
                        "result": "ACK",
                        "data": {
                            "cfgsensor": [{"NID": 1, "NAME": "Door", "PID": [1]}],
                            "cfgzone": [{"NID": 1, "NAME": "Day"}],
                        },
                    },
                )
                m.post(f"{BASE}/user/logout.cgi", payload={"result": "ACK"})

                structure = await client.read_structure()
                assert len(structure.inputs) == 1
                assert structure.inputs[1].name == "Door"
                assert len(structure.sectors) == 1


class TestLoginErrors:
    async def test_panel_busy(self):
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
            client = make_client(session)
            with aioresponses() as m:
                m.get(
                    f"{BASE}/sys/info.cgi",
                    payload={"data": {"sesstate": 1}},
                    headers={"Set-Cookie": "TRACKID=abc"},
                )
                with pytest.raises(PanelBusy):
                    await client.read_structure()

    async def test_invalid_auth(self):
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
            client = make_client(session)
            with aioresponses() as m:
                m.get(
                    f"{BASE}/sys/info.cgi",
                    payload={"data": {"sesstate": -1}},
                    headers={"Set-Cookie": "TRACKID=abc"},
                )
                m.post(f"{BASE}/user/login.cgi", payload={"result": "NAK"})
                m.get(
                    f"{BASE}/sys/info.cgi",
                    payload={"data": {"sesstate": -1}},
                    headers={"Set-Cookie": "TRACKID=abc"},
                )
                with pytest.raises(InvalidAuth):
                    await client.read_structure()


class TestArm:
    async def test_arm_sectors(self):
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
            client = make_client(session)
            with aioresponses() as m:
                m.get(
                    f"{BASE}/sys/info.cgi",
                    payload={"data": {"sesstate": -1}},
                    headers={"Set-Cookie": "TRACKID=abc"},
                )
                m.post(f"{BASE}/user/login.cgi", payload={"result": "ACK"})
                m.post(
                    f"{BASE}/spweco/access.cgi",
                    payload={"result": "ACK", "data": {"authlevel": 2}},
                )
                m.post(
                    f"{BASE}/spweco/activate.cgi",
                    payload={"result": "ACK"},
                )
                m.post(f"{BASE}/user/logout.cgi", payload={"result": "ACK"})

                await client.arm("1234", [1, 2])

    async def test_arm_empty_raises(self):
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
            client = make_client(session)
            with pytest.raises(ValueError, match="nothing to send"):
                await client.arm("1234", [])


class TestDisarm:
    async def test_disarm_sectors(self):
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
            client = make_client(session)
            with aioresponses() as m:
                m.get(
                    f"{BASE}/sys/info.cgi",
                    payload={"data": {"sesstate": -1}},
                    headers={"Set-Cookie": "TRACKID=abc"},
                )
                m.post(f"{BASE}/user/login.cgi", payload={"result": "ACK"})
                m.post(
                    f"{BASE}/spweco/access.cgi",
                    payload={"result": "ACK", "data": {"authlevel": 2}},
                )
                m.post(
                    f"{BASE}/spweco/deactivate.cgi",
                    payload={"result": "ACK"},
                )
                m.post(f"{BASE}/user/logout.cgi", payload={"result": "ACK"})

                await client.disarm("1234", [1])


class TestExcludeInclude:
    async def test_exclude_inputs(self):
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
            client = make_client(session)
            with aioresponses() as m:
                m.get(
                    f"{BASE}/sys/info.cgi",
                    payload={"data": {"sesstate": -1}},
                    headers={"Set-Cookie": "TRACKID=abc"},
                )
                m.post(f"{BASE}/user/login.cgi", payload={"result": "ACK"})
                m.post(
                    f"{BASE}/spweco/access.cgi",
                    payload={"result": "ACK", "data": {"authlevel": 2}},
                )
                m.post(f"{BASE}/spweco/exclude.cgi", payload={"result": "ACK"})
                m.post(f"{BASE}/user/logout.cgi", payload={"result": "ACK"})

                await client.exclude("1234", [1, 2])


class TestInvalidCode:
    async def test_invalid_code(self):
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
            client = make_client(session)
            with aioresponses() as m:
                m.get(
                    f"{BASE}/sys/info.cgi",
                    payload={"data": {"sesstate": -1}},
                    headers={"Set-Cookie": "TRACKID=abc"},
                )
                m.post(f"{BASE}/user/login.cgi", payload={"result": "ACK"})
                m.post(
                    f"{BASE}/spweco/access.cgi",
                    payload={"result": "NAK", "data": {"authlevel": 0}},
                )
                m.post(f"{BASE}/user/logout.cgi", payload={"result": "ACK"})

                with pytest.raises(InvalidCode):
                    await client.arm("0000", [1])

    async def test_invalid_code_with_lockout(self):
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
            client = make_client(session)
            with aioresponses() as m:
                m.get(
                    f"{BASE}/sys/info.cgi",
                    payload={"data": {"sesstate": -1}},
                    headers={"Set-Cookie": "TRACKID=abc"},
                )
                m.post(f"{BASE}/user/login.cgi", payload={"result": "ACK"})
                m.post(
                    f"{BASE}/spweco/access.cgi",
                    payload={
                        "result": "NAK",
                        "data": {"authlevel": 0},
                        "info": {"state": "INHIBIT", "time": 60},
                    },
                )
                m.post(f"{BASE}/user/logout.cgi", payload={"result": "ACK"})

                with pytest.raises(InvalidCode) as exc_info:
                    await client.arm("0000", [1])
                assert exc_info.value.locked_for == 60


class TestConnectionTest:
    async def test_connection_test(self):
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
            client = make_client(session)
            with aioresponses() as m:
                m.get(
                    f"{BASE}/sys/info.cgi",
                    payload={"data": {"sesstate": -1}},
                    headers={"Set-Cookie": "TRACKID=abc"},
                )
                m.post(f"{BASE}/user/login.cgi", payload={"result": "ACK"})
                m.post(
                    f"{BASE}/sys/concheck.cgi",
                    payload={
                        "result": "ACK",
                        "data": {
                            "checkWAN": {"result": True},
                            "checkVPN": {"result": False},
                            "checkSMPT": [{"info": "a@b.com", "result": True}],
                        },
                    },
                )
                m.post(f"{BASE}/user/logout.cgi", payload={"result": "ACK"})

                ct = await client.test_connection()
                assert ct.internet is True
                assert ct.vpn is False
                assert ct.emails == (("a@b.com", True),)


class TestIsBusy:
    async def test_not_busy(self):
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
            client = make_client(session)
            with aioresponses() as m:
                m.get(
                    f"{BASE}/sys/info.cgi",
                    payload={"data": {"sesstate": -1}},
                    headers={"Set-Cookie": "TRACKID=abc"},
                )
                assert await client.is_busy() is False

    async def test_busy(self):
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
            client = make_client(session)
            with aioresponses() as m:
                m.get(
                    f"{BASE}/sys/info.cgi",
                    payload={"data": {"sesstate": 1}},
                    headers={"Set-Cookie": "TRACKID=abc"},
                )
                assert await client.is_busy() is True


class TestCommandRefused:
    async def test_arm_refused(self):
        async with aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar()) as session:
            client = make_client(session)
            with aioresponses() as m:
                m.get(
                    f"{BASE}/sys/info.cgi",
                    payload={"data": {"sesstate": -1}},
                    headers={"Set-Cookie": "TRACKID=abc"},
                )
                m.post(f"{BASE}/user/login.cgi", payload={"result": "ACK"})
                m.post(
                    f"{BASE}/spweco/access.cgi",
                    payload={"result": "ACK", "data": {"authlevel": 2}},
                )
                m.post(f"{BASE}/spweco/activate.cgi", payload={"result": "NAK"})
                m.post(f"{BASE}/user/logout.cgi", payload={"result": "ACK"})

                with pytest.raises(CommandRefused):
                    await client.arm("1234", [1])
