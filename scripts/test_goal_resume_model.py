"""Isolated decision fixtures for #473. No terminal access, worker or input path."""
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import re
import unittest


@dataclass(frozen=True)
class Snapshot:
    role: str = "codex"
    server: str = "server"
    pane: str = "%1"
    process: tuple[int, int] = (23, 100)
    project: str = "project"
    session: str = "session"
    goal: str = "goal"
    exclusive: bool = True
    composer: str = ""
    footer: str = "paused"
    fresh: bool = True
    approval: bool = False
    busy: bool = False
    cancelled: bool = False


def assess(armed, observed, phase):
    """Model the two separate observation points with synthetic UI state only."""
    if phase == "uncertain":
        return "manual-check"
    identity = ("role", "server", "pane", "process", "project", "session", "goal")
    if phase not in {"initial", "staged"} or armed.role != "codex" or not all(
        getattr(armed, key) and getattr(armed, key) == getattr(observed, key) for key in identity
    ):
        return "blocked"
    if any(not state.fresh or not state.exclusive or state.approval or state.busy or state.cancelled
           for state in (armed, observed)):
        return "blocked"
    if armed.footer != "paused" or armed.composer:
        return "blocked"
    if phase == "initial" and observed.footer == "active" and not observed.composer:
        return "already-active"
    if observed.footer != "paused":
        return "blocked"
    if phase == "initial" and observed.composer == "":
        return "ready-for-text"
    if phase == "staged" and observed.composer == "/goal resume":
        return "ready-for-enter"
    return "blocked"


def target(when, now):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", when):
        raise ValueError("Expected absolute UTC")
    value = datetime.fromisoformat(when)
    if not now < value <= now + timedelta(hours=24):
        raise ValueError("Outside fixture window")
    return value


class GoalResumeFixtures(unittest.TestCase):
    def test_idle_active_and_unknown(self):
        armed = Snapshot()
        self.assertEqual(assess(armed, armed, "initial"), "ready-for-text")
        self.assertEqual(assess(armed, replace(armed, footer="active"), "initial"), "already-active")
        for change in (dict(footer="unknown"), dict(fresh=False), dict(busy=True), dict(approval=True),
                       dict(composer="pending"), dict(exclusive=False), dict(cancelled=True)):
            self.assertEqual(assess(armed, replace(armed, **change), "initial"), "blocked")
            self.assertEqual(assess(replace(armed, **change), armed, "initial"), "blocked")
            self.assertEqual(assess(replace(armed, **change), replace(armed, composer="/goal resume"),
                                    "staged"), "blocked")

    def test_identity_change_and_ambiguous_staging(self):
        armed = Snapshot()
        staged = replace(armed, composer="/goal resume")
        self.assertEqual(assess(armed, staged, "staged"), "ready-for-enter")
        for change in (dict(role="antigravity"), dict(server="restarted"), dict(pane="%9"),
                       dict(process=(23, 101)), dict(project="other"), dict(session="other"),
                       dict(goal=""), dict(approval=True), dict(composer=""), dict(cancelled=True),
                       dict(fresh=False), dict(busy=True), dict(exclusive=False)):
            self.assertEqual(assess(armed, replace(staged, **change), "staged"), "blocked")
        self.assertEqual(assess(armed, staged, "uncertain"), "manual-check")
        self.assertEqual(assess(armed, armed, "uncertain"), "manual-check")
        self.assertEqual(assess(armed, replace(armed, footer="active"), "staged"), "blocked")
        self.assertEqual(assess(armed, armed, "unknown"), "blocked")

    def test_utc_target(self):
        now = datetime(2026, 12, 28, tzinfo=timezone.utc)
        self.assertEqual(target("2026-12-28T01:00:00Z", now), now + timedelta(hours=1))
        self.assertEqual(target("2026-12-29T00:00:00Z", now), now + timedelta(hours=24))
        for when in ("2026-12-28T01:00:00", "2026-12-28T00:00:00Z", "2026-12-30T00:00:00Z",
                     "2026-12-29T00:00:01Z", "2026-12-28T01:00:00+02:00", "2026-12-28T23:60:00Z"):
            with self.assertRaises(ValueError):
                target(when, now)


if __name__ == "__main__":
    unittest.main()
