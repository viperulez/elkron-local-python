# elkron-local-python

Python async client library for **Elkron IT500WEB** alarm panel modules over the local network.

The IT500WEB is a network module that provides HTTP/CGI access to Elkron alarm panels (MP500, IT500, and compatible models by URMET S.p.A.).

## Features

- Full async HTTP client for IT500WEB CGI protocol
- Session management (short sessions and persistent open sessions)
- Panel status reading (sectors, inputs, alarms, tampers, faults)
- Arm/disarm sectors, exclude/include inputs
- Event history retrieval
- Clock read/set
- Enable/disable keys and user codes (master code)
- Contact management (master code)
- Connection test (internet, VPN, email)
- Plant structure discovery (inputs, sectors, excludable inputs)
- Module identification (MAC, model, firmware)

## Installation

```bash
pip install elkron-local
```

## Quick Start

```python
import asyncio
import aiohttp
from elkron_local import IT500WebClient, hash_password

async def main():
    pwd = hash_password("your_password")
    jar = aiohttp.DummyCookieJar()
    async with aiohttp.ClientSession(cookie_jar=jar) as session:
        client = IT500WebClient(session, "192.168.1.100", "admin", pwd)

        # Read panel identity
        identity = await client.read_identity()
        print(f"Model: {identity.model}, FW: {identity.firmware}")

        # Read plant structure
        structure = await client.read_structure()
        for s in structure.sectors.values():
            print(f"Sector {s.number}: {s.name}")

        # Read panel state
        state = await client.read_states(structure)
        print(f"Armed level: {state.armed_level}")
        print(f"Alarm: {state.alarm}, Fault: {state.fault}")
        for num, inp in state.inputs.items():
            if inp.open:
                print(f"Input {num}: OPEN")

        # Arm sectors (requires user code)
        await client.arm("1234", [1, 2])

        # Disarm
        await client.disarm("1234", [1, 2])

asyncio.run(main())
```

## Open Session (continuous monitoring)

```python
async def monitor():
    pwd = hash_password("your_password")
    jar = aiohttp.DummyCookieJar()
    async with aiohttp.ClientSession(cookie_jar=jar) as session:
        client = IT500WebClient(session, "192.168.1.100", "admin", pwd)
        structure = await client.read_structure()

        await client.open_session()
        try:
            while True:
                state = await client.read_open_states(structure)
                print(f"Armed: {state.armed_sectors}")
                await asyncio.sleep(2)
                await client.keep_alive()
        finally:
            await client.close_session()
```

## Event History

```python
# Requires user code; period: 1, 7, 30, 90, or 365 days
clock, history = await client.read_history("1234", 7)
for entry in history:
    print(f"{entry.panel_time}: {entry.description} - {entry.name}")
```

## API Reference

### IT500WebClient

| Method | Code | Description |
|--------|------|-------------|
| `read_identity()` | No | Module MAC, model, firmware |
| `read_structure()` | No | Plant inputs, sectors, excludable |
| `read_states(structure)` | No | Full panel state (short session) |
| `open_session()` | No | Start persistent session |
| `read_open_states(structure)` | No | Read from open session |
| `keep_alive()` | No | Reset 120s idle timer |
| `close_session()` | No | Release open session |
| `arm(code, sectors)` | User | Arm sectors |
| `disarm(code, sectors)` | User | Disarm sectors |
| `exclude(code, inputs)` | User | Isolate inputs |
| `include(code, inputs)` | User | Bring back isolated inputs |
| `read_clock(code)` | User | Read panel clock |
| `set_clock(code, when)` | User | Set panel clock |
| `read_history(code, period)` | User | Event history |
| `read_enables(code)` | Master | Keys/users enable state |
| `set_enables(code, ...)` | Master | Enable/disable keys/users |
| `read_contacts(code)` | Master | Notification contacts |
| `edit_contact(code, ...)` | Master | Change contact address |
| `delete_contact(code, ...)` | Master | Delete contact |
| `test_connection()` | No | Internet/VPN/email test |

### Password Hashing

The IT500WEB module uses double-MD5 hashing: `md5(md5(password))`.

```python
from elkron_local import hash_password
hashed = hash_password("my_web_password")
```

## CGI Protocol

The IT500WEB module exposes CGI endpoints over HTTP:

- `/sys/info.cgi` — Module info (no session)
- `/user/login.cgi` — Session login
- `/spweco/plantstructure.cgi` — Plant configuration
- `/spweco/globalstates.cgi` — Global armed/alarm/fault flags
- `/spweco/detailedstates.cgi` — Per-input states
- `/spweco/activate.cgi` — Arm sectors
- `/spweco/deactivate.cgi` — Disarm sectors
- `/spweco/exclude.cgi` — Isolate inputs
- `/spweco/include.cgi` — Include inputs
- `/spweco/gethistory.cgi` — Event history
- `/spweco/getctime.cgi` / `setctime.cgi` — Clock
- `/spweco/getenable.cgi` / `setenable.cgi` — Key/user enables
- `/spweco/getcontacts.cgi` / `setcontacts.cgi` — Contacts
- `/sys/concheck.cgi` — Connection test

See `docs/PROTOCOL.md` for full protocol documentation.

## License

MIT
