from uuid import uuid4

from integrations.outbox import Claim, Delivery, Notice, dispatch_once


class FakeOutbox:
    def __init__(self):
        self.entry = Claim(Notice(uuid4(), uuid4(), None), uuid4())
        self.state = "PENDING"
        self.sweep_calls = 0

    def claim(self):
        if self.state == "PENDING":
            self.state = "LEASED"
            return self.entry
        return None

    def begin(self, claim):
        assert claim == self.entry
        return self.state == "LEASED"

    def finish(self, claim, state):
        assert claim == self.entry
        self.state = state
        return True

    def sweep(self):
        self.sweep_calls += 1
        return 0


def test_timeout_after_external_acceptance_stays_unknown_and_is_not_resent():
    outbox = FakeOutbox()
    accepted = []

    def lose_ack(notice):
        accepted.append(notice)
        raise TimeoutError

    assert dispatch_once(outbox, lose_ack) is None
    assert outbox.state == "PENDING" and outbox.sweep_calls == 0
    assert dispatch_once(outbox, lose_ack, enabled=True) is Delivery.DELIVERY_UNKNOWN
    assert dispatch_once(outbox, lose_ack, enabled=True) is None
    assert accepted == [outbox.entry.notice]
    assert outbox.state is Delivery.DELIVERY_UNKNOWN
