"""Classify UxPlay stdout lines into events, and fold events into state.

No Qt import, ever. This module is a pure function from line to event and
a pure fold from event to state, testable with no event loop and no
display.

Phase 0 handled six lines; Phase 2 implements the full SPEC §2.6 table
with PLAN §1.9 corrections:

* ``lost connection`` matches with optional space after ``***`` — both
  ``***ERROR`` (uxplay.cpp:538) and ``*** ERROR`` (uxplay.cpp:2264) sites.
  Both are LOGI (no ``*** ERROR:`` prefix) so we do NOT rely on that prefix.
* ``seconds since last client feedback`` is LOGE (has ``*** ERROR:`` prefix)
  — classified explicitly before the generic ``*** ERROR:`` rule.
* ``using network ports`` parses both UDP and TCP lists, handles
  non-contiguous bare ``-p`` (PLAN §1.1) and does NOT drive RUNNING.

Parsing is substring/prefix only, never full-line anchored with greedy
captures, so extra trailing text from a future upstream release does not
break a match.

State machine decision (documented here as required):

* ``ServerState`` stays as ``STOPPED → STARTING → RUNNING → STOPPING → STOPPED``
  plus ``FAILED``.  ``CLIENT_CONNECTING`` / ``CONNECTION_CLOSED`` do **not**
  introduce a separate ``CLIENT_CONNECTED`` state — ``fold`` stays in
  ``RUNNING`` and the caller inspects the ``Event`` for UI (allow/block
  buttons, log highlighting).  This keeps the UI mapping simple (status dot
  needs only five colours) and avoids a frequent toggle between RUNNING and
  a transient connected state.  An alternative would be a dedicated
  ``CLIENT_CONNECTED`` state with ``RUNNING ⇄ CLIENT_CONNECTED`` on
  ``CLIENT_CONNECTING`` / ``CONNECTION_CLOSED``; that is left as a future
  option if the UX demands it, but the current choice is RUNNING-only.

Helpers ``parse_ports_line`` and ``is_contiguous`` are exposed for the
firewall lane to reuse; ``firewall_command`` generation itself belongs to
the firewall lane and is not built here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum, auto


class ServerState(Enum):
    STOPPED = auto()
    STARTING = auto()
    RUNNING = auto()
    STOPPING = auto()
    FAILED = auto()


class EventKind(Enum):
    VERSION = auto()
    INITIALIZED = auto()
    USING_PORTS = auto()
    USING_MAC = auto()
    VIDEO_DISABLED = auto()
    AUDIO_DISABLED = auto()
    CLIENT_CONNECTING = auto()
    PIN_ANNOUNCED = auto()
    RESTRICT_REJECTED = auto()
    BLOCKED_REJECTED = auto()
    REJECTING_BUSY = auto()
    NOHOLD_SWITCH = auto()
    CONNECTION_CLOSED = auto()
    LOST_CONNECTION = auto()
    SECONDS_SINCE_FEEDBACK = auto()
    MAX_CONNECTIONS = auto()
    REGISTERED_CLIENT = auto()
    STOPPING = auto()
    UNKNOWN_OPTION = auto()
    SOCKET_ERROR = auto()
    GENERIC_ERROR = auto()
    GENERIC_WARNING = auto()
    OTHER = auto()
    # Backward-compat aliases for Phase 0 names; same values as the new names.
    CLIENT_CONNECTED = CLIENT_CONNECTING
    CLIENT_DISCONNECTED = CONNECTION_CLOSED


@dataclass(frozen=True)
class Event:
    kind: EventKind
    text: str
    pin: str | None = None
    client: str | None = None  # backward compat: "Name (Model)"
    client_name: str | None = None
    client_model: str | None = None
    device_id: str | None = None
    flag: str | None = None
    ip: str | None = None
    mac: str | None = None
    udp_ports: tuple[int, ...] | None = None
    tcp_ports: tuple[int, ...] | None = None
    ports: tuple[int, ...] | None = None  # combined unique sorted
    seconds: int | None = None
    socket_fd: int | None = None


_VERSION_RE = re.compile(r"UxPlay \S+: An Open-Source AirPlay mirroring")
_PIN_RE = re.compile(r'CLIENT MUST NOW ENTER PIN = "(?P<pin>\d{4})"')
_CONNECT_RE = re.compile(
    r"connection request from (?P<name>.+?) \((?P<model>[^)]+)\) with deviceID = (?P<device_id>\S+)"
)
_MAC_RE = re.compile(r"MAC address\s+(?P<mac>[0-9a-fA-F:]+)")
_BLOCKED_RE = re.compile(r"blocked client.*\(clientID\s+(?P<device_id>[^)\s]+)")
_NOHOLD_RE = re.compile(r'"nohold" feature: switch to new connection request from (?P<ip>\S+)')
_REJECTING_RE = re.compile(r"rejecting new connection request from (?P<ip>\S+)")
_CLOSED_RE = re.compile(r"Connection closed on socket\s+(?P<fd>\d+)")
_REGISTERED_RE = re.compile(
    r"registered new client:\s*(?P<name>.+?)\s+DeviceID\s*=\s*(?P<device_id>\S+)"
)
_UNKNOWN_OPTION_RE = re.compile(r"unknown option (?P<flag>\S+), stopping")
_SECONDS_RE = re.compile(r"(?P<seconds>\d+)\s+seconds since last client feedback")
_RESTRICT_RE = re.compile(r'use "-allow (?P<device_id>[^"]+)"')


def parse_ports_line(line: str) -> dict[str, list[int]] | None:
    """Parse a ``using network ports`` line.

    Returns ``{"udp": [...], "tcp": [...], "all": [...]}`` or ``None`` if
    the line does not look like a ports line.  ``all`` is the sorted unique
    set of both lists.  Uses substring search (no full-line anchor) so
    trailing text does not break parsing.
    """
    if "using network ports" not in line:
        return None
    udp_match = re.search(r"UDP\s+([0-9 ]+)", line)
    tcp_match = re.search(r"TCP\s+([0-9 ]+)", line)
    if not udp_match or not tcp_match:
        return None
    try:
        udp_ports = [int(tok) for tok in udp_match.group(1).strip().split() if tok]
        tcp_ports = [int(tok) for tok in tcp_match.group(1).strip().split() if tok]
    except ValueError:
        return None
    if not udp_ports or not tcp_ports:
        return None
    all_ports = sorted(set(udp_ports + tcp_ports))
    return {"udp": udp_ports, "tcp": tcp_ports, "all": all_ports}


def is_contiguous(ports: list[int] | tuple[int, ...] | dict[str, list[int]] | None) -> bool:
    """Return True if *ports* forms a single contiguous range.

    Accepts a plain list/tuple of ints, or the dict returned by
    :func:`parse_ports_line` (uses its ``all`` key, or combines ``udp``+``tcp``).
    A single-element or empty input is considered non-contiguous (empty) or
    contiguous (single) respectively; empty returns False.
    """
    if ports is None:
        return False
    if isinstance(ports, dict):
        if "all" in ports:
            lst: list[int] = list(ports["all"])
        else:
            lst = []
            if "udp" in ports:
                lst.extend(ports["udp"])
            if "tcp" in ports:
                lst.extend(ports["tcp"])
            if not lst and "ports" in ports:  # defensive
                # for older callers that use "ports" key
                extra = ports.get("ports")
                if extra:
                    lst.extend(extra)
        if not lst:
            return False
        uniq = sorted(set(lst))
        if len(uniq) == 1:
            return True
        return uniq == list(range(uniq[0], uniq[0] + len(uniq)))
    # Plain list/tuple — duplicates are not contiguous.
    if not ports:
        return False
    if len(set(ports)) != len(ports):
        return False
    uniq = sorted(set(ports))
    if len(uniq) == 1:
        return True
    return uniq == list(range(uniq[0], uniq[0] + len(uniq)))


def classify(line: str) -> Event:
    """Classify one line of merged UxPlay stdout/stderr."""
    # Most specific / order-sensitive checks first (PLAN §1.9).
    if _VERSION_RE.search(line):
        return Event(EventKind.VERSION, line)
    if "Initialized server socket(s)" in line:
        return Event(EventKind.INITIALIZED, line)

    # LOGE 551 — must be before generic "*** ERROR:" (PLAN §1.9).
    m = _SECONDS_RE.search(line)
    if m:
        try:
            sec = int(m.group("seconds"))
        except ValueError, IndexError:
            sec = None
        return Event(EventKind.SECONDS_SINCE_FEEDBACK, line, seconds=sec)

    # Both lost-connection sites are LOGI with different spacing after ***.
    # Substring is sufficient and avoids anchoring on the prefix.
    if "lost connection" in line:
        return Event(EventKind.LOST_CONNECTION, line)

    m = _PIN_RE.search(line)
    if m:
        return Event(EventKind.PIN_ANNOUNCED, line, pin=m.group("pin"))

    m = _CONNECT_RE.search(line)
    if m:
        name = m.group("name")
        model = m.group("model")
        device_id = m.group("device_id")
        # Backward-compat ``client`` is "Name (Model)" as in Phase 0 test.
        client = f"{name} ({model})"
        return Event(
            EventKind.CLIENT_CONNECTING,
            line,
            client=client,
            client_name=name,
            client_model=model,
            device_id=device_id,
        )

    if "client connections have been restricted" in line or 'use "-allow' in line:
        m2 = _RESTRICT_RE.search(line)
        device_id = m2.group("device_id") if m2 else None
        return Event(EventKind.RESTRICT_REJECTED, line, device_id=device_id)

    if "attempt to connect by blocked client" in line:
        m2 = _BLOCKED_RE.search(line)
        device_id = m2.group("device_id") if m2 else None
        return Event(EventKind.BLOCKED_REJECTED, line, device_id=device_id)

    if '"nohold" feature: switch to new connection request from' in line:
        m2 = _NOHOLD_RE.search(line)
        ip = m2.group("ip") if m2 else None
        # Strip trailing punctuation that logger may append.
        if ip is not None:
            ip = ip.rstrip(".,;:")
        return Event(EventKind.NOHOLD_SWITCH, line, ip=ip)

    if "rejecting new connection request from" in line:
        m2 = _REJECTING_RE.search(line)
        ip = m2.group("ip") if m2 else None
        if ip is not None:
            ip = ip.rstrip(".,;:")
        return Event(EventKind.REJECTING_BUSY, line, ip=ip)

    if "Connection closed on socket" in line:
        m2 = _CLOSED_RE.search(line)
        sock: int | None = None
        if m2 is not None:
            try:
                sock = int(m2.group("fd"))
            except ValueError, IndexError:
                sock = None
        return Event(EventKind.CONNECTION_CLOSED, line, socket_fd=sock)

    if "Max connections reached" in line:
        return Event(EventKind.MAX_CONNECTIONS, line)

    if "registered new client:" in line:
        m2 = _REGISTERED_RE.search(line)
        if m2:
            name = m2.group("name").strip()
            device_id = m2.group("device_id").strip().rstrip(",")
            return Event(
                EventKind.REGISTERED_CLIENT,
                line,
                client=name,
                client_name=name,
                device_id=device_id,
            )
        return Event(EventKind.REGISTERED_CLIENT, line)

    if "using network ports" in line:
        parsed = parse_ports_line(line)
        if parsed is not None:
            udp = tuple(parsed["udp"])
            tcp = tuple(parsed["tcp"])
            all_p = tuple(parsed["all"])
            return Event(
                EventKind.USING_PORTS,
                line,
                udp_ports=udp,
                tcp_ports=tcp,
                ports=all_p,
            )
        return Event(EventKind.USING_PORTS, line)

    if "MAC address" in line:
        m2 = _MAC_RE.search(line)
        mac = m2.group("mac") if m2 else None
        return Event(EventKind.USING_MAC, line, mac=mac)

    if "video_disabled" in line:
        return Event(EventKind.VIDEO_DISABLED, line)

    if "audio_disabled" in line:
        return Event(EventKind.AUDIO_DISABLED, line)

    if "Stopping RAOP Server" in line:
        return Event(EventKind.STOPPING, line)

    m = _UNKNOWN_OPTION_RE.search(line)
    if m:
        return Event(EventKind.UNKNOWN_OPTION, line, flag=m.group("flag"))

    # uxplay keeps running after this, but never becomes ready.
    if "Error initialising socket" in line:
        return Event(EventKind.SOCKET_ERROR, line)

    if "*** ERROR:" in line:
        return Event(EventKind.GENERIC_ERROR, line)

    if "*** WARNING:" in line:
        return Event(EventKind.GENERIC_WARNING, line)

    return Event(EventKind.OTHER, line)


def fold(state: ServerState, event: Event) -> ServerState:
    """Advance the state machine by one event. A pure fold, no side effects.

    Only two events drive state transitions:
    * ``INITIALIZED`` → ``RUNNING`` (sole trigger; PORTS line does not)
    * ``UNKNOWN_OPTION`` → ``FAILED`` (fatal config)
    * ``STOPPING`` → ``STOPPING`` (expected shutdown)

    All other events leave *state* unchanged.  ``CLIENT_CONNECTING`` and
    ``CONNECTION_CLOSED`` intentionally stay in ``RUNNING`` — the caller
    inspects the event for UI (allow/block buttons) rather than tracking a
    separate ``CLIENT_CONNECTED`` state.
    """
    if event.kind is EventKind.UNKNOWN_OPTION:
        return ServerState.FAILED
    if event.kind is EventKind.INITIALIZED:
        return ServerState.RUNNING
    if event.kind is EventKind.STOPPING:
        return ServerState.STOPPING
    return state
