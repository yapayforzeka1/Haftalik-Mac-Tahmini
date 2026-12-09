import providers
import data_provider
from data_provider import FootballDataError, FotMobClient, FotMobError


def match():
    return {
        "id": 575413,
        "utcDate": "2026-12-08T17:45:00+00:00",
        "homeTeam": {"name": "Viking FK"},
        "awayTeam": {"name": "Feyenoord"},
    }


def test_official_sources_log_safe_provider_failures(monkeypatch, capsys):
    monkeypatch.setenv("API_FOOTBALL_KEY", "private-api-key")

    class Football:
        def get_match_details(self, _match_id):
            raise FootballDataError("football-data HTTP 429")

    class ApiFootball:
        def get_match_official_xi(self, *_args):
            raise RuntimeError("private-api-key API-Football HTTP 503")

    class FotMob:
        def get_match_official_xi(self, *_args):
            raise FotMobError("FotMob HTTP hatası (403), endpoint=/matchDetails.")

    monkeypatch.setattr(providers, "APIFootballClient", ApiFootball)
    monkeypatch.setattr(providers, "FotMobClient", FotMob)

    assert providers.official_xi(Football(), match()) is None
    output = capsys.readouterr().out
    assert "source=football-data.org | status=ERROR" in output
    assert "football-data HTTP 429" in output
    assert "source=API-Football | status=ERROR | type=RuntimeError" in output
    assert "source=FotMob | status=ERROR | type=FotMobError" in output
    assert "FotMob HTTP hatası (403), endpoint=/matchDetails." in output
    assert "private-api-key" not in output


def test_predicted_xi_logs_fotmob_exception_without_secrets(monkeypatch, capsys):
    monkeypatch.setenv("API_FOOTBALL_KEY", "private-api-key")

    class FotMob:
        def get_match_predicted_xi(self, *_args):
            raise FotMobError(
                "FotMob HTTP hatası (403), endpoint=/matchDetails; key=private-api-key"
            )

    monkeypatch.setattr(providers, "FotMobClient", FotMob)

    assert providers.source_predicted_xi(match()) is None
    output = capsys.readouterr().out
    assert "match_id" not in output
    assert "575413" in output and "source=FotMob | status=ERROR" in output
    assert "type=FotMobError" in output and "FotMob HTTP hatası (403)" in output
    assert "private-api-key" not in output


def test_fotmob_http_error_includes_requested_endpoint(monkeypatch):
    class Response:
        status_code = 401

    monkeypatch.setattr(data_provider.requests, "get", lambda *_args, **_kwargs: Response())

    try:
        FotMobClient()._get("/matchDetails", params={"matchId": 575418})
    except FotMobError as error:
        assert "HTTP hatası (401)" in str(error)
        assert "endpoint=/matchDetails" in str(error)
    else:
        raise AssertionError("401 yanıtı FotMobError üretmeliydi")
