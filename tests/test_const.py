"""Tests for elkron_local.const — verify all CGI paths and constants."""

from elkron_local.const import (
    CATEGORY_ALARM,
    CATEGORY_FAULT,
    CATEGORY_INFO,
    CATEGORY_TAMPER,
    CGI_ACCESS,
    CGI_ACTIVATE,
    CGI_CLEARALARM,
    CGI_CLEAR_ENABLE,
    CGI_CLOGIN,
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
    CGI_MODE,
    CGI_NETINFO,
    CGI_PLANT_STRUCTURE,
    CGI_REFRESH,
    CGI_SECTION,
    CGI_SET_CLOCK,
    CGI_SET_CONTACTS,
    CGI_SET_ENABLE,
    CGI_SHORTCMD,
    CGI_USER_INFO,
    CONTENT_TYPE_FORM,
    CONTENT_TYPE_JSON,
    CONTACT_TYPE_EMAIL,
    CONTACT_TYPE_VOICE,
    DEFAULT_PLANT_ID,
    DEFAULT_PORT,
    DEFAULT_TECH_CODE,
    DEFAULT_TIMEOUT,
    HISTORY_PERIODS,
    LEVEL_BASE,
    LEVEL_CODE,
    LEVEL_MASTER,
    READY_TIMEOUT,
    RETRY_INTERVAL,
    SESSION_DURATION,
    SETTLE_DELAY,
)


class TestCgiPaths:
    def test_system_paths(self):
        assert CGI_INFO == "/sys/info.cgi"
        assert CGI_MODE == "/sys/mode.cgi"
        assert CGI_CONCHECK == "/sys/concheck.cgi"
        assert CGI_NETINFO == "/sys/netinfo.cgi"

    def test_user_paths(self):
        assert CGI_LOGIN == "/user/login.cgi"
        assert CGI_LOGOUT == "/user/logout.cgi"
        assert CGI_USER_INFO == "/user/info.cgi"
        assert CGI_REFRESH == "/user/refresh.cgi"
        assert CGI_CLOGIN == "/user/clogin.cgi"

    def test_status_paths(self):
        assert CGI_GLOBAL_STATES == "/spweco/globalstates.cgi"
        assert CGI_DETAILED_STATES == "/spweco/detailedstates.cgi"
        assert CGI_PLANT_STRUCTURE == "/spweco/plantstructure.cgi"

    def test_command_paths(self):
        assert CGI_ACTIVATE == "/spweco/activate.cgi"
        assert CGI_DEACTIVATE == "/spweco/deactivate.cgi"
        assert CGI_ACCESS == "/spweco/access.cgi"
        assert CGI_SHORTCMD == "/spweco/shortcmd.cgi"
        assert CGI_CLEARALARM == "/spweco/clearalarm.cgi"

    def test_isolation_paths(self):
        assert CGI_EXCLUDE == "/spweco/exclude.cgi"
        assert CGI_INCLUDE == "/spweco/include.cgi"

    def test_event_paths(self):
        assert CGI_GET_BREAKINGS == "/spweco/getbreakings.cgi"
        assert CGI_GET_FAILURES == "/spweco/getfailures.cgi"
        assert CGI_GET_HISTORY == "/spweco/gethistory.cgi"

    def test_clock_paths(self):
        assert CGI_GET_CLOCK == "/spweco/getctime.cgi"
        assert CGI_SET_CLOCK == "/spweco/setctime.cgi"

    def test_enable_paths(self):
        assert CGI_GET_ENABLE == "/spweco/getenable.cgi"
        assert CGI_SET_ENABLE == "/spweco/setenable.cgi"
        assert CGI_CLEAR_ENABLE == "/spweco/clearenable.cgi"

    def test_contact_paths(self):
        assert CGI_GET_CONTACTS == "/spweco/getcontacts.cgi"
        assert CGI_SET_CONTACTS == "/spweco/setcontacts.cgi"

    def test_section_path(self):
        assert CGI_SECTION == "/spweco/section.cgi"

    def test_all_paths_start_with_slash(self):
        paths = [
            CGI_INFO, CGI_MODE, CGI_CONCHECK, CGI_NETINFO,
            CGI_LOGIN, CGI_LOGOUT, CGI_USER_INFO, CGI_REFRESH, CGI_CLOGIN,
            CGI_GLOBAL_STATES, CGI_DETAILED_STATES, CGI_PLANT_STRUCTURE,
            CGI_ACTIVATE, CGI_DEACTIVATE, CGI_ACCESS, CGI_SHORTCMD, CGI_CLEARALARM,
            CGI_EXCLUDE, CGI_INCLUDE,
            CGI_GET_BREAKINGS, CGI_GET_FAILURES, CGI_GET_HISTORY,
            CGI_GET_CLOCK, CGI_SET_CLOCK,
            CGI_GET_ENABLE, CGI_SET_ENABLE, CGI_CLEAR_ENABLE,
            CGI_GET_CONTACTS, CGI_SET_CONTACTS,
            CGI_SECTION,
        ]
        for path in paths:
            assert path.startswith("/"), f"{path} does not start with /"
            assert path.endswith(".cgi"), f"{path} does not end with .cgi"


class TestAccessLevels:
    def test_levels(self):
        assert LEVEL_BASE == 1
        assert LEVEL_CODE == 2
        assert LEVEL_MASTER == 4
        assert LEVEL_BASE < LEVEL_CODE < LEVEL_MASTER


class TestTimingConstants:
    def test_session_timing(self):
        assert SETTLE_DELAY == 0.8
        assert SESSION_DURATION == 5.0
        assert READY_TIMEOUT == 4.0
        assert RETRY_INTERVAL == 0.5

    def test_session_duration_greater_than_settle(self):
        assert SESSION_DURATION > SETTLE_DELAY


class TestDefaultValues:
    def test_plant_id(self):
        assert DEFAULT_PLANT_ID == "55555555"
        assert len(DEFAULT_PLANT_ID) == 8

    def test_tech_code(self):
        assert DEFAULT_TECH_CODE == "000000"

    def test_port_and_timeout(self):
        assert DEFAULT_PORT == 80
        assert DEFAULT_TIMEOUT == 10.0


class TestContentTypes:
    def test_types(self):
        assert "form-urlencoded" in CONTENT_TYPE_FORM
        assert "json" in CONTENT_TYPE_JSON


class TestHistoryPeriods:
    def test_periods(self):
        assert HISTORY_PERIODS == (1, 7, 30, 90, 365)
        for p in HISTORY_PERIODS:
            assert isinstance(p, int)
            assert p > 0

    def test_sorted(self):
        assert HISTORY_PERIODS == tuple(sorted(HISTORY_PERIODS))


class TestContactTypes:
    def test_types(self):
        assert CONTACT_TYPE_EMAIL == 1
        assert CONTACT_TYPE_VOICE == 4


class TestEventCategories:
    def test_categories(self):
        assert CATEGORY_FAULT == 0
        assert CATEGORY_TAMPER == 1
        assert CATEGORY_ALARM == 2
        assert CATEGORY_INFO == 3
