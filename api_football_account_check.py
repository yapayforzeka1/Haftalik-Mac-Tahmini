"""Safely compare the GitHub API-Football key with an expected account email."""

import hmac
import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


STATUS_URL = "https://v3.football.api-sports.io/status"


def inspect_account(api_key, expected_email, opener=urlopen):
    request = Request(STATUS_URL, headers={"x-apisports-key": api_key})
    with opener(request, timeout=20) as response:
        payload = json.loads(response.read().decode("utf-8"))

    if not isinstance(payload, dict) or payload.get("errors"):
        raise ValueError("API_STATUS_REJECTED")

    account = payload.get("response", {}).get("account", {})
    subscription = payload.get("response", {}).get("subscription", {})
    usage = payload.get("response", {}).get("requests", {})
    actual_email = str(account.get("email") or "").strip()
    if not actual_email:
        raise ValueError("ACCOUNT_EMAIL_MISSING")

    return {
        "matches": hmac.compare_digest(
            actual_email.casefold(), str(expected_email).strip().casefold()
        ),
        "plan": str(subscription.get("plan") or "UNKNOWN")[:40],
        "active": bool(subscription.get("active")),
        "used": usage.get("current", "UNKNOWN"),
        "daily_limit": usage.get("limit_day", "UNKNOWN"),
    }


def main():
    api_key = os.getenv("API_FOOTBALL_KEY", "").strip()
    expected_email = os.getenv("API_FOOTBALL_EXPECTED_EMAIL", "").strip()
    if not api_key or not expected_email:
        print("API_FOOTBALL_ACCOUNT_CHECK | FAIL | MISSING_SECRET")
        return 2

    try:
        result = inspect_account(api_key, expected_email)
    except HTTPError as exc:
        print(f"API_FOOTBALL_ACCOUNT_CHECK | FAIL | HTTP={exc.code}")
        return 1
    except URLError:
        print("API_FOOTBALL_ACCOUNT_CHECK | FAIL | NETWORK_ERROR")
        return 1
    except (TimeoutError, OSError):
        print("API_FOOTBALL_ACCOUNT_CHECK | FAIL | NETWORK_ERROR")
        return 1
    except (ValueError, json.JSONDecodeError) as exc:
        reason = str(exc) if str(exc) in {
            "API_STATUS_REJECTED", "ACCOUNT_EMAIL_MISSING"
        } else "INVALID_STATUS_RESPONSE"
        print(f"API_FOOTBALL_ACCOUNT_CHECK | FAIL | {reason}")
        return 1

    match = "YES" if result["matches"] else "NO"
    active = "YES" if result["active"] else "NO"
    print(
        "API_FOOTBALL_ACCOUNT_CHECK | OK "
        f"| account_match={match} | plan={result['plan']} "
        f"| active={active} | requests={result['used']}/{result['daily_limit']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
