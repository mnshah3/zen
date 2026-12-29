"""Nothing is emailed (the owner's decision, 30 Dec 2026). The morning brief is read on the dashboard: it is kept in
state/briefs, a brief that could not be kept fails the run, and neither it nor the strategy check is sent without --email."""
from pathlib import Path

import pytest

from jobs import daily_brief as b

ROOT = Path(__file__).resolve().parents[1]


def run(save=lambda: None, sent=True, email=False):
    calls = []
    code = b.finish(lambda: (calls.append("save"), save()), lambda: (calls.append("send"), sent)[1], email)
    return code, calls


def broken():
    raise OSError("disk full")


def test_the_brief_is_kept_and_not_sent():
    assert run() == (0, ["save"])


def test_a_brief_that_could_not_be_kept_fails_the_run_and_is_not_sent():
    assert run(save=broken) == (1, ["save"]) and run(save=broken, email=True) == (1, ["save"])


def test_it_is_sent_after_it_is_kept_only_when_asked():
    assert run(email=True) == (0, ["save", "send"]) and run(email=True, sent=False) == (1, ["save", "send"])


def test_the_scheduled_job_has_no_mail_login_and_does_not_ask_for_an_email(monkeypatch):
    text = (ROOT / ".github/workflows/daily_brief.yml").read_text(encoding="utf-8")
    steps = "\n".join(x for x in text.splitlines() if not x.strip().startswith("#"))
    assert "SMTP" not in steps and "MAIL_TO" not in steps and "--email" not in steps and "python -m jobs.daily_brief" in steps
    monkeypatch.setattr("sys.argv", ["daily_brief"])
    assert b.parse_args().email is False


def test_the_strategy_check_keeps_its_list_and_sends_nothing(monkeypatch, tmp_path):
    from datetime import date
    from types import SimpleNamespace

    from jobs import signal_check as s

    class Con:
        def execute(self, _):
            return SimpleNamespace(fetchone=lambda: (date(2026, 12, 29),))

        def close(self):
            pass

    found = [SimpleNamespace(strategy="screen", action="buy", symbol=x) for x in ("AAA", "BBB")]
    monkeypatch.setattr(s, "SENT", tmp_path / "last.json")
    monkeypatch.setattr(s.store, "connect", Con)
    monkeypatch.setattr(s, "STRATEGIES", [SimpleNamespace(name="screen", generate=lambda con, asof: found)])
    monkeypatch.setattr(s.mailer, "send", lambda *a, **k: pytest.fail("it tried to send"))
    monkeypatch.setattr("sys.argv", ["signal_check"])
    assert s.main() == 0 and s._previous() == {"screen:buy:AAA", "screen:buy:BBB"}
    assert s.main() == 0                                     # the same list again: nothing to keep


def test_no_workflow_holds_a_mail_login():
    for f in (ROOT / ".github/workflows").glob("*.yml"):
        steps = "\n".join(x for x in f.read_text(encoding="utf-8").splitlines() if not x.strip().startswith("#"))
        assert "SMTP" not in steps and "MAIL_TO" not in steps and "--email" not in steps, f.name
