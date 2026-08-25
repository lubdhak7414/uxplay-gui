"""Classify UxPlay stdout lines into events, and fold events into state.

No Qt import, ever. This module is a pure function from line to event and
a pure fold from event to state, testable with no event loop and no
display. Phase 0 handles exactly six lines (SPEC.md S:2.6); the rest of the
classifier table is Phase 2 work.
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
    PIN_ANNOUNCED = auto()
    CLIENT_CONNECTED = auto()
    CLIENT_DISCONNECTED = auto()
    STOPPING = auto()
    UNKNOWN_OPTION = auto()
    OTHER = auto()


@dataclass(frozen=True)
class Event:
    kind: EventKind
    text: str
    pin: str | None = None
    client: str | None = None
    flag: str | None = None


_VERSION_RE = re.compile(r"^UxPlay \S+: An Open-Source AirPlay mirroring")
_PIN_RE = re.compile(r'CLIENT MUST NOW ENTER PIN = "(\d+)"')
_CONNECT_RE = re.compile(r"connection request from (?P<client>.+?) with deviceID")
_UNKNOWN_OPTION_RE = re.compile(r"unknown option (?P<flag>\S+), stopping")


def classify(line: str) -> Event:
    """Classify one line of merged UxPlay stdout/stderr."""
    if _VERSION_RE.search(line):
        return Event(EventKind.VERSION, line)
    if "Initialized server socket(s)" in line:
        return Event(EventKind.INITIALIZED, line)
    match = _PIN_RE.search(line)
    if match:
        return Event(EventKind.PIN_ANNOUNCED, line, pin=match.group(1))
    match = _CONNECT_RE.search(line)
    if match:
        return Event(EventKind.CLIENT_CONNECTED, line, client=match.group("client"))
    if "Connection closed on socket" in line:
        return Event(EventKind.CLIENT_DISCONNECTED, line)
    if "Stopping RAOP Server" in line:
        return Event(EventKind.STOPPING, line)
    match = _UNKNOWN_OPTION_RE.search(line)
    if match:
        return Event(EventKind.UNKNOWN_OPTION, line, flag=match.group("flag"))
    return Event(EventKind.OTHER, line)


def fold(state: ServerState, event: Event) -> ServerState:
    """Advance the state machine by one event. A pure fold, no side effects."""
    if event.kind is EventKind.UNKNOWN_OPTION:
        return ServerState.FAILED
    if event.kind is EventKind.INITIALIZED:
        return ServerState.RUNNING
    if event.kind is EventKind.STOPPING:
        return ServerState.STOPPING
    if event.kind is EventKind.CLIENT_DISCONNECTED and state is ServerState.RUNNING:
        return ServerState.RUNNING
    return state
