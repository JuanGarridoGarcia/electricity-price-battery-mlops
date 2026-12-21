"""T-269: the clock of the daily flow (D-078), the Lambda function that asks GitHub to run the
daily workflow, with a made-up GitHub and a made-up parameter store: nothing leaves the
machine."""

import json
from collections.abc import Callable, Mapping

import pytest

from electricity_battery.live import dispatch

TOKEN = "github_pat_11AAAAAAA0secretvalue0ZZZZZZZZZZZZZZZZZZZZ"
REPO = "JuanGarridoGarcia/electricity-price-battery-mlops"
ENV = {"GITHUB_REPOSITORY": REPO, "TOKEN_PARAMETER": "/electricity-battery/github-token"}


class FakeGitHub:
    """Answers each request with the next status of `answers` (an exception is raised)."""

    def __init__(self, *answers: int | OSError) -> None:
        self.answers = list(answers)
        self.requests: list[dict[str, object]] = []

    def __call__(
        self, method: str, url: str, headers: Mapping[str, str], body: bytes | None, timeout: float
    ) -> int:
        self.requests.append(
            {
                "method": method,
                "url": url,
                "headers": dict(headers),
                "body": json.loads(body) if body else None,
                "timeout": timeout,
            }
        )
        answer = self.answers.pop(0)
        if isinstance(answer, OSError):
            raise answer
        return answer


def read_token(asked: list[str]) -> Callable[[str], str]:
    def read(name: str) -> str:
        asked.append(name)
        return TOKEN + "\n"

    return read


def no_wait(waits: list[float]) -> Callable[[float], None]:
    return waits.append


# T-269
def test_a_slot_event_runs_the_daily_workflow_on_main_as_the_clock(
    capsys: pytest.CaptureFixture[str],
) -> None:
    asked: list[str] = []
    github = FakeGitHub(204)
    done = dispatch.run(
        {"action": "dispatch", "slot": "morning"}, read_token(asked), github, environ=ENV
    )
    assert asked == ["/electricity-battery/github-token"]
    (sent,) = github.requests
    assert sent["method"] == "POST"
    assert sent["url"] == (
        f"https://api.github.com/repos/{REPO}/actions/workflows/daily.yml/dispatches"
    )
    assert sent["body"] == {"ref": "main", "inputs": {"slot": "morning", "trigger": "clock"}}
    headers = sent["headers"]
    assert isinstance(headers, dict)
    assert headers["Authorization"] == f"Bearer {TOKEN}"  # the stored newline is dropped
    assert headers["Accept"] == "application/vnd.github+json"
    path = f"/repos/{REPO}/actions/workflows/daily.yml/dispatches"
    assert done == {"method": "POST", "path": path, "status": 204}
    assert TOKEN not in capsys.readouterr().out

    github = FakeGitHub(204)
    dispatch.run({"action": "dispatch", "slot": "evening"}, read_token([]), github, environ=ENV)
    assert github.requests[0]["body"] == {
        "ref": "main",
        "inputs": {"slot": "evening", "trigger": "clock"},
    }


# T-269
def test_the_monday_event_keeps_the_workflow_enabled() -> None:
    github = FakeGitHub(204)
    dispatch.run({"action": "enable"}, read_token([]), github, environ=ENV)
    (sent,) = github.requests
    assert sent["method"] == "PUT"
    assert sent["url"] == f"https://api.github.com/repos/{REPO}/actions/workflows/daily.yml/enable"
    assert sent["body"] is None


# T-269
def test_github_failing_is_tried_three_times_then_reported() -> None:
    waits: list[float] = []
    github = FakeGitHub(502, TimeoutError(f"timed out with {TOKEN}"), 204)
    event = {"action": "dispatch", "slot": "morning"}
    assert dispatch.run(event, read_token([]), github, no_wait(waits), ENV)["status"] == 204
    assert waits == [2.0, 5.0]
    assert [r["timeout"] for r in github.requests] == [dispatch.TIMEOUT_S] * 3
    # Three tries, each within 6 s, plus the waits: inside the function's 30 seconds.
    assert 3 * dispatch.TIMEOUT_S + sum(dispatch.WAITS_S) < 30

    github = FakeGitHub(503, ConnectionResetError(f"reset {TOKEN}"), TimeoutError(TOKEN))
    with pytest.raises(dispatch.ClockError) as failure:
        dispatch.run(event, read_token([]), github, no_wait([]), ENV)
    assert len(github.requests) == 3
    assert "no answer" in str(failure.value)
    assert TOKEN not in str(failure.value)


# T-269
@pytest.mark.parametrize("status", [401, 403, 404, 422])
def test_a_refusal_fails_at_once_with_a_clear_message(status: int) -> None:
    github = FakeGitHub(status, 204, 204)
    with pytest.raises(dispatch.ClockError) as failure:
        dispatch.run({"action": "enable"}, read_token([]), github, no_wait([]), ENV)
    assert len(github.requests) == 1
    assert f"HTTP {status}" in str(failure.value)
    assert "/actions/workflows/daily.yml/enable" in str(failure.value)
    assert TOKEN not in str(failure.value)


# T-269
@pytest.mark.parametrize(
    "event",
    [{}, {"action": "dispatch"}, {"action": "dispatch", "slot": "noon"}, {"action": "delete"}],
)
def test_an_unknown_event_is_refused_before_reading_the_token(event: dict[str, str]) -> None:
    asked: list[str] = []
    github = FakeGitHub()
    with pytest.raises(dispatch.ClockError, match="unknown event"):
        dispatch.run(event, read_token(asked), github, environ=ENV)
    assert asked == []
    assert github.requests == []


# T-269
def test_an_empty_token_is_refused() -> None:
    github = FakeGitHub()
    with pytest.raises(dispatch.ClockError, match="empty"):
        dispatch.run({"action": "enable"}, lambda name: " \n", github, environ=ENV)
    assert github.requests == []


# T-269
def test_the_real_http_reports_github_statuses(monkeypatch: pytest.MonkeyPatch) -> None:
    """urllib's HTTPError is a status, not an exception, for `send` (no network used)."""
    import urllib.error
    import urllib.request
    from email.message import Message
    from io import BytesIO

    class Answer:
        status = 204

        def __enter__(self) -> Answer:
            return self

        def __exit__(self, *args: object) -> None:
            return None

    seen: list[urllib.request.Request] = []

    def fake_open(request: urllib.request.Request, timeout: float) -> Answer:
        seen.append(request)
        if request.get_method() == "PUT":
            raise urllib.error.HTTPError(
                request.full_url, 401, "Bad credentials", Message(), BytesIO()
            )
        return Answer()

    monkeypatch.setattr(urllib.request, "urlopen", fake_open)
    url = "https://api.github.com/x"
    assert dispatch.urllib_http("POST", url, {"A": "b"}, b"{}", 6.0) == 204
    assert dispatch.urllib_http("PUT", url, {}, None, 6.0) == 401
    assert seen[0].get_header("A") == "b"
    assert seen[0].data == b"{}"
