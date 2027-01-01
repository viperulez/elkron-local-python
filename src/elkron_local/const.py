"""Constants for IT500WEB CGI protocol.

CGI paths consolidated from three independent implementations:
- stefanodr/ha-elkron-mp500
- giorgioparri/ha-elkron-it500web
- aripiz/ha-elkron-mp500
"""

from __future__ import annotations

# --- CGI endpoint paths ---

# System
CGI_INFO = "/sys/info.cgi"
CGI_MODE = "/sys/mode.cgi"
CGI_CONCHECK = "/sys/concheck.cgi"
CGI_NETINFO = "/sys/netinfo.cgi"

# User/session
CGI_LOGIN = "/user/login.cgi"
CGI_LOGOUT = "/user/logout.cgi"
CGI_USER_INFO = "/user/info.cgi"
CGI_REFRESH = "/user/refresh.cgi"
CGI_CLOGIN = "/user/clogin.cgi"

# Panel status
CGI_GLOBAL_STATES = "/spweco/globalstates.cgi"
CGI_DETAILED_STATES = "/spweco/detailedstates.cgi"
CGI_PLANT_STRUCTURE = "/spweco/plantstructure.cgi"

# Panel control
CGI_ACTIVATE = "/spweco/activate.cgi"
CGI_DEACTIVATE = "/spweco/deactivate.cgi"
CGI_ACCESS = "/spweco/access.cgi"
CGI_SHORTCMD = "/spweco/shortcmd.cgi"
CGI_CLEARALARM = "/spweco/clearalarm.cgi"

# Isolation
CGI_EXCLUDE = "/spweco/exclude.cgi"
CGI_INCLUDE = "/spweco/include.cgi"

# Events
CGI_GET_BREAKINGS = "/spweco/getbreakings.cgi"
CGI_GET_FAILURES = "/spweco/getfailures.cgi"
CGI_GET_HISTORY = "/spweco/gethistory.cgi"

# Clock
CGI_GET_CLOCK = "/spweco/getctime.cgi"
CGI_SET_CLOCK = "/spweco/setctime.cgi"

# Enable/disable keys and users
CGI_GET_ENABLE = "/spweco/getenable.cgi"
CGI_SET_ENABLE = "/spweco/setenable.cgi"
CGI_CLEAR_ENABLE = "/spweco/clearenable.cgi"

# Contacts
CGI_GET_CONTACTS = "/spweco/getcontacts.cgi"
CGI_SET_CONTACTS = "/spweco/setcontacts.cgi"

# Section navigation (switches to enables/contacts page)
CGI_SECTION = "/spweco/section.cgi"

# --- Access levels ---

LEVEL_BASE = 1
LEVEL_CODE = 2
LEVEL_MASTER = 4

# --- Session timing ---

SETTLE_DELAY = 0.8
SESSION_DURATION = 5.0
READY_TIMEOUT = 4.0
RETRY_INTERVAL = 0.5

# --- Event categories ---

CATEGORY_FAULT = 0
CATEGORY_TAMPER = 1
CATEGORY_ALARM = 2
CATEGORY_INFO = 3

# --- Default credentials ---

DEFAULT_PLANT_ID = "55555555"
DEFAULT_TECH_CODE = "000000"

# --- HTTP defaults ---

DEFAULT_PORT = 80
DEFAULT_TIMEOUT = 10.0
CONTENT_TYPE_FORM = "application/x-www-form-urlencoded; charset=UTF-8"
CONTENT_TYPE_JSON = "application/json"

# --- History periods (days) ---

HISTORY_PERIODS = (1, 7, 30, 90, 365)

# --- Contact types ---

CONTACT_TYPE_EMAIL = 1
CONTACT_TYPE_VOICE = 4
