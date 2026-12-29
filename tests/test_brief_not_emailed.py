"""The morning brief is read on the dashboard and is not emailed (the owner's decision, 30 Dec 2026): it is kept in
state/briefs, a brief that could not be kept fails the run, and nothing is sent unless --email asks for it."""
from pathlib import Path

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
