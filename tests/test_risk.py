import dataclasses
import random

import pytest

from apex.risk import INSTRUMENTS, Account, Limits, Proposal, RiskKernel, load_kernel


@pytest.fixture
def k():
    return load_kernel()


EUR = Proposal("EURUSD", 1, 1.10, 0.0010)


def test_starting_state_matches_the_brief(k):
    assert k.account.remaining == pytest.approx(400)
    assert k.budget() == (15.0, "tier")


def test_size_never_exceeds_budget_and_includes_costs(k):
    v = k.evaluate(EUR)
    # 10 pips + 0.2 slippage + $7 commission = $109 a lot; $15 buys 0.13 lots.
    assert v.lots == pytest.approx(0.13)
    assert v.planned_risk == pytest.approx(14.17)


def test_yen_quote_is_converted(k):
    i = INSTRUMENTS["USDJPY"]
    assert i.loss_per_lot(0.098, 150.0) == pytest.approx(0.1 * 100_000 / 150 + 7)


@pytest.mark.parametrize("remaining,risk", [(401, 20), (400, 15), (350, 10), (300, 5), (250, 0), (10, 0)])
def test_ladder(k, remaining, risk):
    k.account.floor = k.account.balance - remaining
    assert k.tier_risk() == risk or remaining <= 250 and k.budget()[0] == 0


def test_two_losses_stop_the_day_then_reset(k):
    for i in range(2):
        k.opened(str(i), 14); k.closed(str(i), -14)
    assert not k.evaluate(EUR).approved
    k.new_day()
    assert k.evaluate(EUR).approved


def test_daily_and_three_day_limits(k):
    k.account.book(-50)
    assert k.budget() == (0.0, "daily loss")
    k.new_day(); assert k.budget()[0] > 0
    k.account.floor = -1e9              # isolate the three-day rule from the ladder
    k.account.book(-49); k.new_day()
    k.account.book(-49)
    assert k.budget() == (pytest.approx(1.0), "daily loss")
    k.limits = dataclasses.replace(k.limits, max_daily_loss=1000)
    assert k.budget() == (pytest.approx(2.0), "three-day loss")


def test_combined_open_risk(k):
    k.opened("a", 15)
    assert k.budget() == (10.0, "combined open risk")
    k.opened("b", 10)
    assert not k.evaluate(EUR).approved


def test_floating_loss_counts(k):
    k.mark(-45)
    assert k.budget()[0] == pytest.approx(5.0)


def test_stop_can_only_tighten(k):
    k.opened("a", 10); k.stop_moved("a", 4)
    with pytest.raises(ValueError):
        k.stop_moved("a", 6)


def test_duplicate_ticket_refused(k):
    k.opened("a", 10)
    with pytest.raises(ValueError):
        k.opened("a", 10)


def test_halt_blocks_everything(k):
    k.halt("stale prices")
    assert not k.evaluate(EUR).approved


@pytest.mark.parametrize("bad", [0, -1, float("nan"), float("inf")])
def test_bad_stop_refused(k, bad):
    assert not k.evaluate(dataclasses.replace(EUR, stop_distance=bad)).approved


def test_minimum_lot_too_big_is_refused(k):
    assert not k.evaluate(Proposal("XAUUSD", 1, 4000.0, 40.0)).approved


def test_risk_cannot_be_configured_to_grow_with_losses():
    with pytest.raises(ValueError):
        Limits(250, 50, 150, 25, 2, ((400, 10), (300, 20)))


def test_trailing_floor_ratchets_on_balance_only():
    a = Account(25_000, 25_000, 24_250, "trailing", 750, 750)
    a.equity = 25_300; assert a.floor == 24_250
    a.equity = a.balance
    a.book(200); assert a.floor == 24_450
    a.book(-100); assert a.floor == 24_450
    b = Account(25_000, 25_000, 24_250, "trailing_lock", 750, 750)
    b.book(2_000); assert b.floor == 25_000


def test_firm_daily_limit_is_part_of_remaining():
    a = Account(25_000, 25_000, 23_000, "static", 2_000, 300)
    assert a.remaining == 300


def test_random_sequences_never_breach():
    """Whatever the outcomes, planned-size losses cannot reach the firm's floor."""
    rng = random.Random(1)
    for _ in range(300):
        k = load_kernel()
        for _day in range(30):
            k.new_day()
            start = k.account.balance
            for i in range(6):
                v = k.evaluate(Proposal("EURUSD", 1, 1.1, rng.uniform(0.0004, 0.003)))
                if v.approved:
                    k.opened(str(i), v.planned_risk)
                    k.closed(str(i), v.planned_risk * rng.choice([-1, -1, -1, 1, 2]))
            assert start - k.account.balance <= 50 + 1e-6 or k.account.balance > start
        assert k.account.remaining >= 250 - 1e-6
