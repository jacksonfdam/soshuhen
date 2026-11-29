from app.sources.health import COOLDOWN_SECONDS, FAILURES_TO_TRIP, SourceHealth, describe


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_a_site_is_benched_after_consecutive_failures_and_only_announced_once():
    health = SourceHealth(Clock())
    tripped = [health.record_failure("a") for _ in range(FAILURES_TO_TRIP)]
    assert tripped == [False] * (FAILURES_TO_TRIP - 1) + [True]
    assert not health.allows("a")
    assert health.allows("b")


def test_a_success_resets_the_count():
    health = SourceHealth(Clock())
    for _ in range(FAILURES_TO_TRIP - 1):
        health.record_failure("a")
    health.record_success("a")
    assert health.record_failure("a") is False
    assert health.allows("a")


def test_one_probe_after_the_cooldown_rebenches_on_failure():
    clock = Clock()
    health = SourceHealth(clock)
    for _ in range(FAILURES_TO_TRIP):
        health.record_failure("a")
    clock.now += COOLDOWN_SECONDS
    assert health.allows("a")
    assert health.record_failure("a") is True
    assert not health.allows("a")


def test_describe_names_the_class_when_the_message_is_empty():
    assert describe(RuntimeError("")) == "RuntimeError"
    assert describe(RuntimeError("boom")) == "boom"
