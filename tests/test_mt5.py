"""The MT5 programs, compiled as C++ and run against a simulated terminal.

This checks the logic. It does not replace compiling in MetaEditor and a demo account.
"""
import random
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from apex.firm import NEW_YORK, PROGRAMS, payout_status
from apex.risk import load_kernel
from tests.mt5.translate import program as to_cpp

ROOT = Path(__file__).parent.parent
HERE = ROOT / "tests/mt5"
GUARD = ROOT / "mt5/RiskGuard"
pytestmark = pytest.mark.skipif(not shutil.which("g++"), reason="needs g++")


def names(file):
    return re.findall(r'^\{"(\w+)", \[\]', (HERE / file).read_text(), re.M)


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("mt5")
    jobs = []
    for program, include, source in [("scenarios", "guard.inc", "RiskGuard.mq5"),
                                     ("bridge", "bridge.inc", "TelegramBridge.mq5"),
                                     ("agent", "agent.inc", "ApexAgent.mq5"), ("macro", "macro.inc", "ApexMacro.mq5"),
                                     ("core", None, None)]:
        if source:
            (out / include).write_text(to_cpp(GUARD / source))
        jobs.append(subprocess.Popen(["g++", "-std=c++17", "-O1", "-w", f"-I{out}", f"-I{HERE}", f"-I{GUARD}",
                                      str(HERE / f"{program}.cpp"), "-o", str(out / program)]))
    assert [j.wait() for j in jobs] == [0, 0, 0, 0, 0]
    return out


def run(binary, *args, text=None):
    return subprocess.run([str(binary), *args], input=text, capture_output=True, text=True, timeout=120)


@pytest.mark.parametrize("name", names("scenarios.cpp"))
def test_guard(built, name):
    r = run(built / "scenarios", name)
    assert r.returncode == 0, r.stdout


@pytest.mark.parametrize("name", names("bridge.cpp"))
def test_bridge(built, name):
    r = run(built / "bridge", name)
    assert r.returncode == 0, r.stdout


@pytest.mark.parametrize("name", names("agent.cpp"))
def test_agent(built, name):
    r = run(built / "agent", name)
    assert r.returncode == 0, r.stdout


@pytest.mark.parametrize("name", names("macro.cpp"))
def test_macro(built, name):
    r = run(built / "macro", name)
    assert r.returncode == 0, r.stdout


REASONS = {1: "account breached", 2: "lockdown", 3: "consecutive losses: waiting for next day",
           4: "daily profit reached", 10: "tier", 11: "combined open risk", 12: "distance to lockdown",
           13: "daily loss", 14: "three-day loss"}


def test_same_decisions_as_the_python_kernel(built):
    rng = random.Random(1)
    lines, expected = [], []
    for _ in range(20_000):
        k = load_kernel(ROOT / "config/account.toml")
        a = k.account
        a.balance = round(rng.uniform(23_900, 25_600), 2)
        a.equity = round(a.balance + rng.choice([0, rng.uniform(-60, 60)]), 2)
        a.floor = round(a.balance - rng.choice([rng.uniform(-20, 1250), rng.choice([250, 300, 350, 400])]), 2)
        a.day_reference = k._day_start = round(max(a.balance, a.equity) + rng.choice([0, rng.uniform(0, 70)]), 2)
        k._day_balance = round(a.balance - rng.uniform(-60, 140), 2)
        three = round(k._day_start + rng.choice([0, rng.uniform(0, 160)]), 2)
        k._day_starts.extend([three, k._day_start])
        three = max(k._day_starts)
        k.consecutive_losses = rng.choice([0, 0, 0, 1, 2])
        k.open_risk = {"x": round(rng.choice([0, rng.uniform(0, 26)]), 2)}
        per_lot = rng.uniform(5, 4000)
        daily = [round(rng.uniform(-50, 300), 2) for _ in range(rng.randrange(9))]
        status = payout_status(PROGRAMS["instant_standard"], 25_000, a.balance, daily)
        lines.append(" ".join(map(repr, (a.balance, a.equity, a.floor, a.daily_floor, a.day_reference, k._day_balance,
                                         three, k.consecutive_losses, k.open_risk["x"], per_lot,
                                         status.qualifying_days, status.best_day))))
        expected.append((*k.budget(), per_lot, status.required_profit))
    out = run(built / "core", text="\n".join(lines)).stdout.splitlines()
    assert len(out) == len(expected)
    seen = set()
    for line, (budget, reason, per_lot, target) in zip(out, expected):
        b, why, lots, t = line.split()
        assert float(b) == pytest.approx(budget, abs=1e-7)
        assert REASONS[int(why)] == reason
        assert float(lots) * per_lot <= budget + 1e-6
        assert (float(lots) + 0.01) * per_lot > budget or float(lots) == 50      # and no smaller than needed
        assert float(t) == pytest.approx(target)
        seen.add(int(why))
    assert seen == set(REASONS)


def test_new_york_time_and_trading_days(built):
    t, times = datetime(2024, 1, 1, tzinfo=timezone.utc), []
    while t.year < 2032:
        times.append(t)
        t += timedelta(minutes=30)
    out = run(built / "core", "times", text="\n".join(str(int(t.timestamp())) for t in times)).stdout.splitlines()
    assert len(out) == len(times)
    epoch = datetime(1970, 1, 1).date()
    for t, line in zip(times, out):
        offset, day, previous, left = map(int, line.split())
        ny = t.astimezone(NEW_YORK)
        assert offset == ny.utcoffset().total_seconds()
        expected = (ny.replace(tzinfo=None) + timedelta(hours=7)).date()
        while expected.weekday() >= 5:
            expected += timedelta(days=1)
        assert day == (expected - epoch).days
        assert (epoch + timedelta(days=previous)).weekday() < 5 and 1 <= day - previous <= 3
        assert left == 86400 - (ny.replace(tzinfo=None) + timedelta(hours=7) - datetime(1970, 1, 1)).seconds


def test_default_settings_match_the_account_file():
    source = (GUARD / "RiskGuard.mq5").read_text()
    given = {n: v for n, v in re.findall(r"^input \w+\s+(\w+)\s*=\s*([^;]+);", source, re.M)}
    k = load_kernel(ROOT / "config/account.toml")
    lim, a = k.limits, k.account
    want = {"InpInitialBalance": a.initial_balance, "InpOverallBuffer": a.overall_buffer,
            "InpFirmDailyLoss": a.daily_loss_limit, "InpLockdownRemaining": lim.lockdown_remaining,
            "InpMaxDailyLoss": lim.max_daily_loss, "InpMaxThreeDayLoss": lim.max_three_day_loss,
            "InpMaxOpenRisk": lim.max_open_risk, "InpMaxLosses": lim.max_consecutive_losses,
            "InpStopAfterDayProfit": lim.stop_after_day_profit}
    for i, (floor, risk) in enumerate(lim.tiers, 1):
        want[f"InpTier{i}Remaining"], want[f"InpTier{i}Risk"] = floor, risk
    assert {n: float(given[n]) for n in want} == want
    assert given["InpMode"] == "MODE_ALERT_ONLY"          # changing anything must be a deliberate choice


def test_no_secret_is_stored():
    source = (GUARD / "TelegramBridge.mq5").read_text()
    assert 'InpBotToken = "";' in source and "InpChatId   = 0;" in source
