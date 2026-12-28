from datetime import datetime, timedelta

import pytest

from apex.firm import (NEW_YORK, PROGRAMS, may_close, may_open, minimum_payout_profit, must_flatten,
                       payout_status)
from apex.risk import load_kernel

PRO = PROGRAMS["instant_pro"]


def test_smallest_possible_payout_on_25k():
    assert minimum_payout_profit(PRO, 25_000) == pytest.approx(833.33, abs=0.01)


def test_three_hundred_in_three_days_is_not_payable():
    s = payout_status(PRO, 25_000, 25_300, [100, 100, 100])
    assert not s.eligible and s.qualifying_days == 0
    assert s.missing[0] == "5 more days of at least $125"


def test_firm_example_of_the_consistency_rule():
    days = [1_500] + [1_000] * 8 + [500]
    assert payout_status(PRO, 100_000, 110_000, days).eligible
    assert not payout_status(PRO, 100_000, 110_000, [1_600] + [1_000] * 8 + [400]).eligible


def test_recovering_a_loss_is_not_profit():
    s = payout_status(PRO, 25_000, 25_000, [-350, 125, 125, 100])
    assert s.profit == 0 and not s.eligible


def at(h, m, s=0):
    return datetime(2026, 7, 1, h, m, s, tzinfo=NEW_YORK)


def test_rollover_and_minimum_hold():
    assert may_open(at(16, 54))[0] and not may_open(at(16, 56))[0] and may_open(at(17, 1))[0]
    assert not may_close(at(10, 0, 40), at(10, 0), 5.0, protective=False)[0]
    assert may_close(at(10, 0, 40), at(10, 0), -5.0, protective=False)[0]
    assert may_close(at(10, 0, 40), at(10, 0), 5.0, protective=True)[0]
    assert not may_close(at(17, 3), at(16, 57), 5.0, protective=False)[0]
    assert may_close(at(17, 3), at(12, 0), 5.0, protective=False)[0]


def test_partial_positions_go_flat_before_rollover():
    assert must_flatten(at(16, 50), True) and not must_flatten(at(16, 50), False)
    assert not must_flatten(at(12, 0), True)


def test_kernel_stops_after_a_qualifying_day():
    k = load_kernel()
    k.account.book(125)
    assert k.budget() == (0.0, "daily profit reached")
    k.new_day()
    assert k.budget()[0] > 0
