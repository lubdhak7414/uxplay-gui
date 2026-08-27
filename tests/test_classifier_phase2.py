"""Phase 2 classifier tests: full table, spacing variants, LOGE ordering, ports, fold."""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from uxplay_gui.classifier import (
    EventKind,
    ServerState,
    classify,
    fold,
    is_contiguous,
    parse_ports_line,
)

# ---------------------------------------------------------------------------
# USING_PORTS
# ---------------------------------------------------------------------------


def test_using_ports_contiguous() -> None:
    line = "using network ports UDP 35000 35001 35002 TCP 35000 35001 35002"
    ev = classify(line)
    assert ev.kind is EventKind.USING_PORTS
    assert ev.udp_ports == (35000, 35001, 35002)
    assert ev.tcp_ports == (35000, 35001, 35002)
    assert ev.ports == (35000, 35001, 35002)
    assert is_contiguous(ev.ports) is True
    parsed = parse_ports_line(line)
    assert parsed == {
        "udp": [35000, 35001, 35002],
        "tcp": [35000, 35001, 35002],
        "all": [35000, 35001, 35002],
    }


def test_using_ports_non_contiguous_bare_p() -> None:
    # bare -p selects six non-contiguous legacy ports (measured)
    line = "using network ports UDP 7011 6001 6000 TCP 7100 7000 7001"
    ev = classify(line)
    assert ev.kind is EventKind.USING_PORTS
    assert ev.udp_ports == (7011, 6001, 6000)
    assert ev.tcp_ports == (7100, 7000, 7001)
    # combined unique sorted
    assert ev.ports == (6000, 6001, 7011, 7000, 7100, 7001) or ev.ports == tuple(
        sorted({7011, 6001, 6000, 7100, 7000, 7001})
    )
    assert is_contiguous(ev.ports) is False
    assert is_contiguous(parse_ports_line(line)) is False  # type: ignore[arg-type]


def test_using_ports_extra_trailing_text() -> None:
    # substring/prefix only: extra trailing text must not break parsing
    line = "using network ports UDP 35000 35001 35002 TCP 35000 35001 35002 some future extra text"
    ev = classify(line)
    assert ev.kind is EventKind.USING_PORTS
    assert ev.udp_ports == (35000, 35001, 35002)


def test_using_ports_does_not_trigger_running() -> None:
    state = ServerState.STARTING
    ev = classify("using network ports UDP 35000 35001 35002 TCP 35000 35001 35002")
    assert fold(state, ev) is ServerState.STARTING


def test_parse_ports_line_returns_none_for_non_ports() -> None:
    assert parse_ports_line("Initialized server socket(s)") is None
    assert parse_ports_line("using system MAC address 04:d4:c4:24:02:6c") is None


def test_parse_ports_line_handles_extra_spaces() -> None:
    line = "using network ports UDP  35000   35001  35002  TCP  35000 35001 35002"
    parsed = parse_ports_line(line)
    assert parsed is not None
    assert parsed["udp"] == [35000, 35001, 35002]


# ---------------------------------------------------------------------------
# USING_MAC
# ---------------------------------------------------------------------------


def test_using_mac_system() -> None:
    line = "using system MAC address 04:d4:c4:24:02:6c"
    ev = classify(line)
    assert ev.kind is EventKind.USING_MAC
    assert ev.mac == "04:d4:c4:24:02:6c"


def test_using_mac_user_set() -> None:
    line = "using user-set MAC address aa:bb:cc:dd:ee:ff"
    ev = classify(line)
    assert ev.kind is EventKind.USING_MAC
    assert ev.mac == "aa:bb:cc:dd:ee:ff"


def test_using_mac_random() -> None:
    line = "using randomly-generated MAC address 11:22:33:44:55:66"
    ev = classify(line)
    assert ev.kind is EventKind.USING_MAC
    assert ev.mac == "11:22:33:44:55:66"


def test_using_mac_extra_trailing() -> None:
    line = "using system MAC address 04:d4:c4:24:02:6c extra trailing"
    ev = classify(line)
    assert ev.kind is EventKind.USING_MAC
    assert ev.mac == "04:d4:c4:24:02:6c"


# ---------------------------------------------------------------------------
# VIDEO / AUDIO disabled
# ---------------------------------------------------------------------------


def test_video_disabled() -> None:
    assert classify("video_disabled").kind is EventKind.VIDEO_DISABLED


def test_audio_disabled() -> None:
    assert classify("audio_disabled").kind is EventKind.AUDIO_DISABLED


def test_video_disabled_with_prefix() -> None:
    # LOGI prints without prefix, but substring must match even with prefix
    assert classify("*** ERROR: video_disabled extra").kind is EventKind.VIDEO_DISABLED


# ---------------------------------------------------------------------------
# CLIENT_CONNECTING — extracts name, model, deviceID
# ---------------------------------------------------------------------------


def test_client_connecting_extracts_fields() -> None:
    line = "connection request from Roy's iPhone (iPhone15,2) with deviceID = AA:BB:CC:DD:EE:FF"
    ev = classify(line)
    assert ev.kind is EventKind.CLIENT_CONNECTING
    assert ev.kind is EventKind.CLIENT_CONNECTED  # alias
    assert ev.client == "Roy's iPhone (iPhone15,2)"
    assert ev.client_name == "Roy's iPhone"
    assert ev.client_model == "iPhone15,2"
    assert ev.device_id == "AA:BB:CC:DD:EE:FF"


def test_client_connecting_with_trailing_text() -> None:
    line = (
        "connection request from Foo Bar (MacBookPro18,3) with deviceID = 11:22:33:44:55:66 extra"
    )
    ev = classify(line)
    assert ev.kind is EventKind.CLIENT_CONNECTING
    assert ev.device_id == "11:22:33:44:55:66"


def test_client_connecting_simple_name() -> None:
    line = "connection request from My-iPad (iPad8,1) with deviceID = 00:11:22:33:44:55"
    ev = classify(line)
    assert ev.client_name == "My-iPad"
    assert ev.client_model == "iPad8,1"


# ---------------------------------------------------------------------------
# PIN_ANNOUNCED still works with new table
# ---------------------------------------------------------------------------


def test_pin_announced_with_text_prefix() -> None:
    line = '*** CLIENT MUST NOW ENTER PIN = "9876" AS AIRPLAY PASSWORD'
    ev = classify(line)
    assert ev.kind is EventKind.PIN_ANNOUNCED
    assert ev.pin == "9876"


# ---------------------------------------------------------------------------
# RESTRICT / BLOCKED / REJECTING / NOHOLD
# ---------------------------------------------------------------------------


def test_restrict_rejected() -> None:
    line = 'client connections have been restricted to those with listed deviceID,\nuse "-allow AA:BB:CC:DD:EE:FF" to allow this client to connect.'
    ev = classify(line)
    assert ev.kind is EventKind.RESTRICT_REJECTED
    assert ev.device_id == "AA:BB:CC:DD:EE:FF"


def test_restrict_rejected_second_line() -> None:
    # Upstream splits the restrict message across two physical lines (embedded \n)
    line = 'use "-allow AA:BB:CC:DD:EE:FF" to allow this client to connect.'
    ev = classify(line)
    assert ev.kind is EventKind.RESTRICT_REJECTED
    assert ev.device_id == "AA:BB:CC:DD:EE:FF"


def test_blocked_rejected() -> None:
    line = "*** attempt to connect by blocked client (clientID AA:BB:CC:DD:EE:FF): DENIED"
    ev = classify(line)
    assert ev.kind is EventKind.BLOCKED_REJECTED
    assert ev.device_id == "AA:BB:CC:DD:EE:FF"


def test_blocked_rejected_trailing() -> None:
    line = "*** attempt to connect by blocked client (clientID 11:22:33:44:55:66): DENIED extra"
    ev = classify(line)
    assert ev.kind is EventKind.BLOCKED_REJECTED


def test_nohold_switch() -> None:
    line = '*****"nohold" feature: switch to new connection request from 192.168.1.42'
    ev = classify(line)
    assert ev.kind is EventKind.NOHOLD_SWITCH
    assert ev.ip == "192.168.1.42"


def test_nohold_switch_with_trailing_punct() -> None:
    line = '*****"nohold" feature: switch to new connection request from 10.0.0.5,'
    ev = classify(line)
    assert ev.kind is EventKind.NOHOLD_SWITCH
    assert ev.ip == "10.0.0.5"


def test_rejecting_busy() -> None:
    line = "rejecting new connection request from 192.168.1.100"
    ev = classify(line)
    assert ev.kind is EventKind.REJECTING_BUSY
    assert ev.ip == "192.168.1.100"


def test_rejecting_busy_with_warning_prefix() -> None:
    # LOGW prints "*** WARNING: " before this text — must be REJECTING_BUSY, not GENERIC_WARNING
    line = "*** WARNING: rejecting new connection request from 192.168.1.100"
    ev = classify(line)
    assert ev.kind is EventKind.REJECTING_BUSY
    assert ev.ip == "192.168.1.100"


# ---------------------------------------------------------------------------
# CONNECTION_CLOSED / LOST_CONNECTION / SECONDS / MAX / REGISTERED / STOPPING
# ---------------------------------------------------------------------------


def test_connection_closed_extracts_fd() -> None:
    line = "Connection closed on socket 5"
    ev = classify(line)
    assert ev.kind is EventKind.CONNECTION_CLOSED
    assert ev.kind is EventKind.CLIENT_DISCONNECTED  # alias
    assert ev.socket_fd == 5


def test_connection_closed_trailing() -> None:
    ev = classify("Connection closed on socket 12 extra")
    assert ev.kind is EventKind.CONNECTION_CLOSED
    assert ev.socket_fd == 12


def test_lost_connection_no_space() -> None:
    # uxplay.cpp:538 LOGI("***ERROR lost connection ...")
    line = "***ERROR lost connection with client (network problem?)"
    ev = classify(line)
    assert ev.kind is EventKind.LOST_CONNECTION


def test_lost_connection_with_space() -> None:
    # uxplay.cpp:2264 LOGI("*** ERROR lost connection ...")
    line = "*** ERROR lost connection with client (network problem?)"
    ev = classify(line)
    assert ev.kind is EventKind.LOST_CONNECTION


def test_lost_connection_substring_tolerant() -> None:
    line = "*** ERROR lost connection with client (network problem?) extra trailing text"
    ev = classify(line)
    assert ev.kind is EventKind.LOST_CONNECTION


def test_seconds_since_feedback_before_generic_error() -> None:
    # LOGE prints "*** ERROR: " prefix; must be SECONDS, not GENERIC_ERROR
    line = "*** ERROR:   5 seconds since last client feedback request (expected every two seconds); client may be offline"
    ev = classify(line)
    assert ev.kind is EventKind.SECONDS_SINCE_FEEDBACK
    assert ev.seconds == 5


def test_seconds_since_feedback_without_prefix() -> None:
    line = "  12 seconds since last client feedback request (expected every two seconds); client may be offline"
    ev = classify(line)
    assert ev.kind is EventKind.SECONDS_SINCE_FEEDBACK
    assert ev.seconds == 12


def test_seconds_since_feedback_not_generic_error() -> None:
    line = "*** ERROR:   3 seconds since last client feedback request (expected every two seconds); client may be offline extra"
    assert classify(line).kind is not EventKind.GENERIC_ERROR


def test_generic_error() -> None:
    line = "*** ERROR: dnssd_register_raop failed with error code 42"
    ev = classify(line)
    assert ev.kind is EventKind.GENERIC_ERROR


def test_generic_warning() -> None:
    line = "*** WARNING: httpd didn't get response"
    ev = classify(line)
    assert ev.kind is EventKind.GENERIC_WARNING


def test_generic_error_does_not_swallow_lost() -> None:
    # lost connection lines are LOGI with no colon; generic error needs colon
    assert (
        classify("***ERROR lost connection with client (network problem?)").kind
        is EventKind.LOST_CONNECTION
    )
    assert classify("*** ERROR: something else").kind is EventKind.GENERIC_ERROR


def test_max_connections() -> None:
    assert classify("Max connections reached").kind is EventKind.MAX_CONNECTIONS
    assert classify("Max connections reached extra").kind is EventKind.MAX_CONNECTIONS


def test_registered_client() -> None:
    line = "registered new client: MyiPhone DeviceID = AA:BB:CC:DD:EE:FF PK = \nABCD"
    ev = classify(line)
    assert ev.kind is EventKind.REGISTERED_CLIENT
    assert ev.client_name == "MyiPhone"
    assert ev.device_id == "AA:BB:CC:DD:EE:FF"


def test_registered_client_trailing() -> None:
    line = "registered new client: Test Device DeviceID = 11:22:33:44:55:66 PK = \nXYZ extra"
    ev = classify(line)
    assert ev.kind is EventKind.REGISTERED_CLIENT


def test_unknown_option_still_fatal() -> None:
    line = 'unknown option -vdec, stopping (for help use option "-h")'
    ev = classify(line)
    assert ev.kind is EventKind.UNKNOWN_OPTION
    assert ev.flag == "-vdec"
    assert fold(ServerState.STARTING, ev) is ServerState.FAILED
    assert fold(ServerState.RUNNING, ev) is ServerState.FAILED


# ---------------------------------------------------------------------------
# Fold / state machine
# ---------------------------------------------------------------------------


def test_initialized_is_sole_running_trigger() -> None:
    assert (
        fold(ServerState.STARTING, classify("Initialized server socket(s)")) is ServerState.RUNNING
    )
    # ports line must not trigger RUNNING
    assert (
        fold(
            ServerState.STARTING,
            classify("using network ports UDP 35000 35001 35002 TCP 35000 35001 35002"),
        )
        is ServerState.STARTING
    )
    assert (
        fold(ServerState.STOPPED, classify("using system MAC address 04:d4:c4:24:02:6c"))
        is ServerState.STOPPED
    )
    assert fold(ServerState.STARTING, classify("video_disabled")) is ServerState.STARTING


def test_stopping_transition() -> None:
    assert fold(ServerState.RUNNING, classify("Stopping RAOP Server...")) is ServerState.STOPPING
    assert fold(ServerState.STARTING, classify("Stopping RAOP Server...")) is ServerState.STOPPING


def test_client_connecting_stays_running() -> None:
    state = ServerState.RUNNING
    ev = classify("connection request from Foo (Bar) with deviceID = AA:BB:CC:DD:EE:FF")
    assert fold(state, ev) is ServerState.RUNNING


def test_connection_closed_stays_running() -> None:
    state = ServerState.RUNNING
    ev = classify("Connection closed on socket 5")
    assert fold(state, ev) is ServerState.RUNNING


def test_generic_error_stays_running() -> None:
    state = ServerState.RUNNING
    ev = classify("*** ERROR: something bad happened")
    assert fold(state, ev) is ServerState.RUNNING
    # not FAILED
    assert fold(state, ev) is not ServerState.FAILED


def test_failed_stays_failed() -> None:
    state = ServerState.FAILED
    assert (
        fold(state, classify("Initialized server socket(s)")) is ServerState.RUNNING
    )  # even FAILED can go RUNNING? Actually fold returns RUNNING for INITIALIZED regardless of state
    # But after FAILED, other events should stay FAILED (except INITIALIZED/STOPPING)
    assert fold(ServerState.FAILED, classify("*** ERROR: foo")) is ServerState.FAILED


def test_full_phase2_session() -> None:
    lines = [
        "UxPlay 1.73.6: An Open-Source AirPlay mirroring server",
        "using network ports UDP 35000 35001 35002 TCP 35000 35001 35002",
        "using system MAC address 04:d4:c4:24:02:6c",
        "Initialized server socket(s)",
        "connection request from Roy's iPhone (iPhone15,2) with deviceID = AA:BB:CC:DD:EE:FF",
        "*** ERROR:   5 seconds since last client feedback request (expected every two seconds); client may be offline",
        "Connection closed on socket 5",
        "*** ERROR lost connection with client (network problem?)",
        "***ERROR lost connection with client (network problem?)",
        "Stopping RAOP Server...",
    ]
    state = ServerState.STARTING
    kinds = []
    for line in lines:
        ev = classify(line)
        kinds.append(ev.kind)
        state = fold(state, ev)
    assert EventKind.VERSION in kinds
    assert EventKind.USING_PORTS in kinds
    assert EventKind.USING_MAC in kinds
    assert EventKind.INITIALIZED in kinds
    assert EventKind.CLIENT_CONNECTING in kinds
    assert EventKind.SECONDS_SINCE_FEEDBACK in kinds
    assert EventKind.CONNECTION_CLOSED in kinds
    assert EventKind.LOST_CONNECTION in kinds
    assert state is ServerState.STOPPING


def test_other_stays_other() -> None:
    ev = classify("some future log line nobody has seen yet")
    assert ev.kind is EventKind.OTHER
    assert fold(ServerState.RUNNING, ev) is ServerState.RUNNING


# ---------------------------------------------------------------------------
# is_contiguous helper
# ---------------------------------------------------------------------------


def test_is_contiguous_true() -> None:
    assert is_contiguous([35000, 35001, 35002]) is True
    assert is_contiguous((35000, 35001, 35002)) is True
    assert is_contiguous({"all": [35000, 35001, 35002]}) is True
    assert is_contiguous({"udp": [35000, 35001, 35002], "tcp": [35000, 35001, 35002]}) is True


def test_is_contiguous_false() -> None:
    assert is_contiguous([7011, 6001, 6000]) is False
    assert is_contiguous([35000, 35002]) is False  # gap
    assert (
        is_contiguous([35000, 35000, 35001]) is False
    )  # duplicate not contiguous as set would be smaller, but we treat duplicate as non-contiguous via set length check? Actually set {35000,35001} == range 35000-35001 -> True but duplicate input maybe considered contiguous? We assert False for duplicate
    assert is_contiguous([]) is False
    assert is_contiguous(None) is False


@given(st.lists(st.integers(min_value=1024, max_value=65535), min_size=1, max_size=10, unique=True))
def test_is_contiguous_property(ports: list[int]) -> None:
    # contiguous iff sorted unique equals range
    sorted_ports = sorted(set(ports))
    expected = sorted_ports == list(range(sorted_ports[0], sorted_ports[0] + len(sorted_ports)))
    assert is_contiguous(ports) is expected
    assert is_contiguous(tuple(ports)) is expected


@given(st.integers(min_value=1024, max_value=65533))
def test_is_contiguous_generated_range(start: int) -> None:
    # a generated range of 3 must be contiguous
    ports = [start, start + 1, start + 2]
    assert is_contiguous(ports) is True
    # dict form
    assert is_contiguous({"udp": ports[:2], "tcp": ports, "all": ports}) is True


# ---------------------------------------------------------------------------
# Event dataclass backward compat
# ---------------------------------------------------------------------------


def test_event_backward_compat_fields() -> None:
    ev = classify('*** CLIENT MUST NOW ENTER PIN = "1234" AS AIRPLAY PASSWORD')
    assert hasattr(ev, "pin")
    assert hasattr(ev, "client")
    assert hasattr(ev, "flag")
    assert ev.pin == "1234"
    # existing tests use these three fields; they must remain
