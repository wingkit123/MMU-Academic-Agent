"""Offline unit tests for feedback links and doctor troubleshooting output."""
from mmu_agent import doctor, feedback


def test_feedback_links_enforce_https_only(monkeypatch):
    default_links = feedback.feedback_links()
    assert default_links[0] == ("feedback_form", "https://forms.gle/JXTtbiwBb6zJVbfc9")
    assert default_links[1] == ("feedback_github", feedback.GITHUB_ISSUES_URL)

    monkeypatch.setattr(feedback, "FEEDBACK_FORM_URL", "")
    links = feedback.feedback_links()
    assert links == [("feedback_github", feedback.GITHUB_ISSUES_URL)]

    monkeypatch.setattr(feedback, "FEEDBACK_FORM_URL", "https://forms.gle/example123")
    links_with_form = feedback.feedback_links()
    assert links_with_form[0] == ("feedback_form", "https://forms.gle/example123")
    assert links_with_form[1] == ("feedback_github", feedback.GITHUB_ISSUES_URL)

    monkeypatch.setattr(feedback, "FEEDBACK_FORM_URL", "javascript:alert(1)")
    assert feedback.feedback_links() == [("feedback_github", feedback.GITHUB_ISSUES_URL)]


def test_doctor_text_includes_feedback_hint_when_action_needed(monkeypatch):
    monkeypatch.setattr(feedback, "FEEDBACK_FORM_URL", "https://forms.gle/example123")
    report = {
        "status": "action_needed",
        "checks": [{"name": "snapshot", "status": "warn", "detail": "stale", "hint": r"Run .\mmu.cmd refresh"}],
        "next_step": r"Run .\mmu.cmd refresh",
    }
    text = doctor.render_text(report, color=False)
    assert "https://forms.gle/example123" in text
    assert "never passwords or IDs" in text

    ready_report = {"status": "ready", "checks": [], "next_step": "All set."}
    ready_text = doctor.render_text(ready_report, color=False)
    assert "Need help?" not in ready_text
