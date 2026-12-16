"""Which event gets the light."""

from custom_components.notification_light.events import Event, Events, Look, Priority

LOOK = Look((0, 255, 0), 100, None)


def ongoing(event_id: str, priority: Priority = Priority.NORMAL) -> Event:
    return Event(event_id, priority, LOOK)


def one_off(event_id: str, priority: Priority = Priority.NORMAL) -> Event:
    return Event(event_id, priority, LOOK, 3)


def shown_in_order(events: Events) -> list[str]:
    order = []
    while events.playing:
        order.append(events.playing.event_id)
        events.advance()
    return order


def test_the_most_important_ongoing_event_shows_and_gives_way_when_cancelled() -> None:
    events = Events()
    events.start(ongoing("leak", Priority.HIGH))
    events.start(ongoing("mail"))
    events.start(ongoing("laundry"))
    assert events.showing.event_id == "leak"
    events.cancel("leak")
    assert events.showing.event_id == "laundry"
    events.cancel("laundry")
    assert events.showing.event_id == "mail"
    events.cancel("mail")
    assert events.showing is None


def test_updating_an_ongoing_event_changes_it_without_adding_another() -> None:
    events = Events()
    events.start(ongoing("mail"))
    events.start(ongoing("laundry"))
    events.start(ongoing("mail", Priority.HIGH))
    assert events.showing == ongoing("mail", Priority.HIGH)
    assert list(events.ongoing) == ["mail", "laundry"]


def test_one_offs_play_by_priority_then_age_without_interrupting() -> None:
    events = Events()
    events.start(ongoing("mail", Priority.CRITICAL))
    events.play(one_off("first", Priority.LOW))
    events.play(one_off("second"))
    events.play(one_off("third"))
    events.play(one_off("alert", Priority.CRITICAL))
    assert events.showing.event_id == "first"
    assert shown_in_order(events) == ["first", "alert", "second", "third"]
    assert events.showing.event_id == "mail"


def test_a_one_off_replaces_a_waiting_one_but_not_the_one_that_plays() -> None:
    events = Events()
    events.play(one_off("goal"))
    events.play(one_off("goal"))
    events.play(one_off("end"))
    events.play(one_off("goal"))
    assert shown_in_order(events) == ["goal", "goal", "end"]


def test_cancelling_the_one_that_plays_takes_the_next() -> None:
    events = Events()
    events.play(one_off("goal"))
    events.play(one_off("end"))
    events.cancel("goal")
    assert events.showing.event_id == "end"


def test_one_offs_that_wait_are_cancelled_by_id_and_everything_is_cleared_at_once() -> None:
    events = Events()
    events.start(ongoing("mail"))
    for event_id in ("goal", "end", "doorbell"):
        events.play(one_off(event_id))
    events.cancel("end")
    assert [event.event_id for event in events.waiting] == ["doorbell"]
    assert events.showing.event_id == "goal"
    events.clear()
    assert events.showing is None
    assert events.waiting == []


def test_quiet_hours_hide_ongoing_events_and_drop_one_offs() -> None:
    events = Events()
    events.start(ongoing("mail", Priority.HIGH))
    events.play(one_off("playing"))
    events.play(one_off("waiting"))
    events.set_quiet(True)
    events.play(one_off("late", Priority.HIGH))
    events.play(one_off("leak", Priority.CRITICAL))
    assert shown_in_order(events) == ["playing", "leak"]
    assert events.showing is None
    events.start(ongoing("fire", Priority.CRITICAL))
    assert events.showing.event_id == "fire"
    events.cancel("fire")
    events.set_quiet(False)
    assert events.showing.event_id == "mail"
