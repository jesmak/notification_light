"""Which event the light shows: the ongoing ones by priority, and the one-offs one at a time from a queue."""

from dataclasses import dataclass
from enum import IntEnum


class Priority(IntEnum):
    """How important an event is."""

    LOW = 1
    NORMAL = 2
    HIGH = 3
    CRITICAL = 4


@dataclass(frozen=True)
class Look:
    """What the light shows for an event."""

    rgb_color: tuple[int, int, int] | None
    brightness_pct: int
    effect: str | None


@dataclass(frozen=True)
class Event:
    """Something to show. An event with a duration is a one-off, one without lasts until it is cancelled."""

    event_id: str
    priority: Priority
    look: Look
    duration: float | None = None


class Events:
    """Everything that wants the light."""

    def __init__(self) -> None:
        """Start with nothing to show."""
        self.ongoing: dict[str, Event] = {}
        self.waiting: list[Event] = []
        self.playing: Event | None = None
        self.quiet = False

    @property
    def showing(self) -> Event | None:
        """Return the one-off that is playing, or else the most important ongoing event, the newest among equals."""
        if self.playing:
            return self.playing
        visible = [event for event in reversed(self.ongoing.values()) if self._allowed(event)]
        return max(visible, key=lambda event: event.priority, default=None)

    def start(self, event: Event) -> None:
        """Add an ongoing event, or update the one with the same ID."""
        self.ongoing[event.event_id] = event

    def play(self, event: Event) -> None:
        """Queue a one-off, in the place of a waiting one with the same ID."""
        if not self._allowed(event):
            return
        for index, other in enumerate(self.waiting):
            if other.event_id == event.event_id:
                self.waiting[index] = event
                break
        else:
            self.waiting.append(event)
        if self.playing is None:
            self.advance()

    def advance(self) -> None:
        """End the one-off that is playing and take the next: the most important one, the oldest among equals."""
        self.playing = max(self.waiting, key=lambda event: event.priority, default=None)
        if self.playing:
            self.waiting.remove(self.playing)

    def cancel(self, event_id: str) -> None:
        """Remove every event with the ID, the one that is playing included."""
        self.ongoing.pop(event_id, None)
        self.waiting = [event for event in self.waiting if event.event_id != event_id]
        if self.playing and self.playing.event_id == event_id:
            self.advance()

    def clear(self) -> None:
        """Remove everything."""
        self.ongoing.clear()
        self.waiting.clear()
        self.playing = None

    def set_quiet(self, quiet: bool) -> None:
        """Make the light quiet, or let it show again. The one-offs that wait are dropped, as they would be old news afterwards."""
        self.quiet = quiet
        self.waiting = [event for event in self.waiting if self._allowed(event)]

    def _allowed(self, event: Event) -> bool:
        return not self.quiet or event.priority is Priority.CRITICAL
