# IT500WEB CGI Protocol Documentation

## Overview

The IT500WEB is a network module by Elkron (URMET S.p.A.) that provides HTTP/CGI access to alarm panels over the local network. Compatible models include MP500, IT500, and other Elkron panels with network modules.

The module serves one session at a time, shared with its own web page and the mobile app (Hi-Connect).

## Authentication

### Password Hashing

The module uses double-MD5 hashing: `md5(md5(password))`, sent as lowercase hexadecimal.

### Session Flow

1. `GET /sys/info.cgi` — Cookie-less. Returns module info and `sesstate` (-1 = free). Sets `TRACKID` cookie.
2. `POST /user/login.cgi` — Body: `{"user": "admin", "pwd": "<hash>"}`. Returns `{"result": "ACK"}` on success.
3. All subsequent requests carry `Cookie: TRACKID=<value>`.
4. `POST /user/logout.cgi` — Ends the session. The module also drops sessions after 120s idle.

### Access Levels

| Level | Name | Operations |
|-------|------|-----------|
| 1 | Base | Status reading, connection test |
| 2 | Code | Arm/disarm, exclude/include, clock, history |
| 4 | Master | Enables (keys/users), contacts |

To elevate: `POST /spweco/access.cgi` with `{"code": "1234"}`. Returns `{"result": "ACK", "data": {"authlevel": 2}}`.

Wrong codes lock access. The `info.state` field returns `"INHIBIT"` with a `time` in seconds.

After an operation at an elevated level, the session is logged out (the code is never kept).

## CGI Endpoints

### System (no session required for info.cgi)

| Path | Method | Description |
|------|--------|-------------|
| `/sys/info.cgi` | GET | Module info: model, firmware, backend, session state |
| `/sys/mode.cgi` | GET | Module mode |
| `/sys/concheck.cgi` | POST | Connection test (internet, VPN, email) |
| `/sys/netinfo.cgi` | GET | Network info (MAC address) |

### Session

| Path | Method | Description |
|------|--------|-------------|
| `/user/login.cgi` | POST | Login: `{"user": "...", "pwd": "..."}` |
| `/user/logout.cgi` | POST | Logout (body: `{}`) |
| `/user/info.cgi` | GET | Session info (used to check session validity) |
| `/user/refresh.cgi` | GET | Reset 120s idle timer |
| `/user/clogin.cgi` | POST | Cloud login variant |

### Panel Status

| Path | Method | Level | Description |
|------|--------|-------|-------------|
| `/spweco/plantstructure.cgi` | GET | 1 | Plant config: inputs (cfgsensor), sectors (cfgzone), excludable inputs (exsensor) |
| `/spweco/globalstates.cgi` | GET | 1 | Global flags: I (armed level), A (alarm), F (fault), O (any open), X (any excluded) |
| `/spweco/detailedstates.cgi` | GET | 1 | Per-input states (sensorstate) and armed sectors (activezone) |
| `/spweco/getbreakings.cgi` | GET | 1 | Active alarms and tampers (category 1=tamper, 2=alarm) |
| `/spweco/getfailures.cgi` | GET | 1 | Active faults (category 0) |

### Panel Commands

| Path | Method | Level | Body | Description |
|------|--------|-------|------|-------------|
| `/spweco/access.cgi` | POST | 1 | `{"code": "1234"}` | Elevate session |
| `/spweco/activate.cgi` | POST | 2 | `{"zone": [1, 2]}` | Arm sectors |
| `/spweco/deactivate.cgi` | POST | 2 | `{"zone": [1, 2]}` | Disarm sectors |
| `/spweco/exclude.cgi` | POST | 2 | `{"sensor": [1, 3]}` | Isolate inputs |
| `/spweco/include.cgi` | POST | 2 | `{"sensor": [1, 3]}` | Bring back isolated inputs |
| `/spweco/shortcmd.cgi` | POST | 2 | Various | Quick commands |
| `/spweco/clearalarm.cgi` | POST | 2 | `{}` | Clear alarm memory |

### Clock

| Path | Method | Level | Body | Description |
|------|--------|-------|------|-------------|
| `/spweco/getctime.cgi` | GET | 2 | — | Read panel clock: `{DAY, MT, YR, HR, MIN, SEC}` |
| `/spweco/setctime.cgi` | POST | 2 | `{DAY, MT, YR, HR, MIN, SEC}` | Set panel clock (YR = 2-digit) |

### History

| Path | Method | Level | Body | Description |
|------|--------|-------|------|-------------|
| `/spweco/gethistory.cgi` | POST | 2 | `{"event": 0, "period": N}` | Event history (N = 1/7/30/90/365 days). Takes 15-20s. |

### Enables (Master Code)

| Path | Method | Level | Description |
|------|--------|-------|-------------|
| `/spweco/section.cgi` | POST | 4 | Enter enables page: `{"sid": 1}`, leave: `{"sid": 0}` |
| `/spweco/getenable.cgi` | GET | 4 | Read keys, users, remote access, remote disarm |
| `/spweco/setenable.cgi` | POST | 4 | Enable items: `{"general": [...], "keys": [...], "users": [...]}` |
| `/spweco/clearenable.cgi` | POST | 4 | Disable items (same format) |

General names: `locsupp` (technician), `remsupp` (remote access), `remswoff` (remote disarm).

### Contacts (Master Code)

| Path | Method | Level | Description |
|------|--------|-------|-------------|
| `/spweco/getcontacts.cgi` | GET | 4 | Read contacts: type 1=email, 4=voice, other=SMS |
| `/spweco/setcontacts.cgi` | POST | 4 | Edit (mode=0) or delete (mode=-1) contact |

## Response Format

All CGI endpoints return JSON:

```json
{
  "result": "ACK",
  "data": { ... }
}
```

On error: `{"result": "NAK"}` or HTTP 404 (session lost or level too low).

HTTP 503: module restarting.

## State Reading Flow

1. After login, the module starts refreshing states from the panel.
2. States are initially stale (from previous session). Fresh data arrives 0-2.6s later.
3. `detailedstates.cgi` may return NAK initially — retry for up to 4s.
4. Read `detailedstates.cgi` first, then `globalstates.cgi` (fresher after detailed).
5. If `A` flag is set, also read `getbreakings.cgi` to distinguish alarms from tampers.
6. If `F` flag is set, also read `getfailures.cgi`.

## Plant Structure Format

```json
{
  "cfgsensor": [
    {"NID": 1, "NAME": "Front door", "PID": [1, 2]}
  ],
  "cfgzone": [
    {"NID": 1, "NAME": "Day zone"}
  ],
  "exsensor": [
    {"NID": 1}
  ]
}
```

- `cfgsensor`: inputs. `NID` = number, `NAME` = label, `PID` = sector numbers.
- `cfgzone`: sectors. `NID` = number, `NAME` = label.
- `exsensor`: inputs that can be isolated. May be absent.

## Detailed States Format

```json
{
  "sensorstate": [
    {"ID": 1, "O": true, "A": false, "X": false}
  ],
  "activezone": [1, 2]
}
```

- `sensorstate`: only inputs with non-zero flags appear. `O` = open, `A` = alarm/tamper, `X` = excluded.
- `activezone`: armed sector numbers.

## Security Notes

- The module uses HTTP (no TLS) on the local network
- Password is double-MD5 hashed but not salted
- Only one session at a time — the web page and app share it
- Wrong access codes trigger lockout (INHIBIT state with timer)
- The module's clock has no timezone and may drift
