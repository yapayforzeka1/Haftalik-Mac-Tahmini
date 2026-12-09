import io
import json

from api_football_account_check import inspect_account


def status_response(email="known@example.com", plan="Free"):
    return {
        "errors": [],
        "response": {
            "account": {"email": email},
            "subscription": {"plan": plan, "active": True},
            "requests": {"current": 4, "limit_day": 100},
        },
    }


def test_status_check_confirms_email_without_returning_email_or_key():
    expected_request = {}

    def opener(request, timeout):
        expected_request["key"] = request.get_header("X-apisports-key")
        expected_request["timeout"] = timeout
        return io.BytesIO(json.dumps(status_response()).encode("utf-8"))

    result = inspect_account("private-api-key", "known@example.com", opener)

    assert result == {
        "matches": True,
        "plan": "Free",
        "active": True,
        "used": 4,
        "daily_limit": 100,
    }
    assert expected_request == {"key": "private-api-key", "timeout": 20}
    assert "email" not in result and "private-api-key" not in str(result)


def test_status_check_detects_a_different_account_case_insensitively():
    def opener(_request, timeout):
        return io.BytesIO(json.dumps(status_response()).encode("utf-8"))

    result = inspect_account("private-api-key", "other@example.com", opener)

    assert result["matches"] is False
    assert result["plan"] == "Free"
