from __future__ import annotations

import os
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

BASE_URL = "https://api.football-data.org/v4"
API_FOOTBALL_BASE_URL = "https://v3.football.api-sports.io"

COMPETITION_CODE = "CL"
REQUEST_TIMEOUT = 30
API_FOOTBALL_REQUEST_TIMEOUT = 12
API_FOOTBALL_CL_LEAGUE_ID = 2
FOTMOB_BASE_URL = "https://www.fotmob.com/api/data"
FOTMOB_REQUEST_TIMEOUT = 12
ESPN_BASE_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/uefa.champions"
ESPN_REQUEST_TIMEOUT = 12
_ESPN_SCOREBOARD_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
UEFA_BASE_URL = "https://match.uefa.com/v5"
UEFA_REQUEST_TIMEOUT = 10
UEFA_CL_COMPETITION_ID = 3


class FootballDataError(RuntimeError):
    pass


class APIFootballError(RuntimeError):
    pass


# Only remove complete club-designator words; never substrings inside names.
_CLUB_WORDS = {"fc", "cf", "afc", "sk", "fk", "ac", "club", "football", "calcio"}
_TEAM_ALIASES = {
    "racing de lens": "lens",
    "racing club de lens": "lens",
    "rc lens": "lens",
    "sporting clube de portugal": "sporting portugal",
    "sporting cp": "sporting portugal",
    "sporting lisbon": "sporting portugal",
    # Verified club-name variants: football-data.org vs FotMob fixtures.
    "lask linz": "lask",
    "feyenoord rotterdam": "feyenoord",
    "como 1907": "como",
    # Conservative known-name variants for the seven 22:00 fixtures.
    # Aliases still require matching *both* teams and kickoff time.
    "internazionale milano": "inter",
    "internazionale": "inter",
    "inter milan": "inter",
    "inter milano": "inter",
    "brugge kv": "brugge",
    "brugge": "brugge",
    "atletico de madrid": "atletico madrid",
    "atletico madrid": "atletico madrid",
    "bayern munchen": "bayern munich",
    "bayern munich": "bayern munich",
    "psv eindhoven": "psv",
    "psv": "psv",
    "ssc napoli": "napoli",
    "napoli": "napoli",
    "lille osc": "lille",
    "lille": "lille",
    "rb leipzig": "leipzig",
    "rasenballsport leipzig": "leipzig",
    "leipzig": "leipzig",
}


def _normalize_team_name(value: str) -> str:
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(c for c in value if not unicodedata.combining(c)).casefold()
    import re
    words = re.findall(r"[a-z0-9]+", value)
    normalized = " ".join(w for w in words if w not in _CLUB_WORDS)
    return _TEAM_ALIASES.get(normalized, normalized)


def _team_names_match(name_a: str, name_b: str) -> bool:
    a, b = _normalize_team_name(name_a), _normalize_team_name(name_b)
    if not a or not b:
        return False
    if a == b:
        return True
    # Do not accept arbitrary substrings or generic shared words.
    a_words, b_words = set(a.split()), set(b.split())
    return (len(a_words) >= 2 and len(b_words) >= 2
            and len(a_words & b_words) >= 2
            and (len(a_words & b_words) / max(len(a_words), len(b_words))) >= 0.75)


class FootballDataClient:
    """Rate-limit-conscious wrapper around football-data.org."""

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key or os.environ.get("FOOTBALL_DATA_API_KEY", "")
        if not self.api_key:
            raise FootballDataError("FOOTBALL_DATA_API_KEY eksik.")

    def _get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        response = requests.get(
            f"{BASE_URL}{path}",
            headers={"X-Auth-Token": self.api_key},
            params=params or {},
            timeout=REQUEST_TIMEOUT,
        )

        if response.status_code == 429:
            reset = response.headers.get("X-RequestCounter-Reset", "bilinmiyor")
            raise FootballDataError(
                f"football-data.org rate limit (429), reset={reset}s"
            )

        if response.status_code in {401, 403}:
            raise FootballDataError(
                f"football-data.org yetki hatası ({response.status_code})."
            )

        response.raise_for_status()
        return response.json()

    def get_matches(self) -> list[dict[str, Any]]:
        return self._get(f"/competitions/{COMPETITION_CODE}/matches").get(
            "matches", []
        )

    def get_match_details(self, match_id: int) -> dict[str, Any]:
        response = requests.get(
            f"{BASE_URL}/matches/{match_id}",
            headers={
                "X-Auth-Token": self.api_key,
                "X-Unfold-Lineups": "true",
                "X-Unfold-Bookings": "true",
                "X-Unfold-Subs": "true",
            },
            timeout=REQUEST_TIMEOUT,
        )

        if response.status_code == 429:
            reset = response.headers.get("X-RequestCounter-Reset", "bilinmiyor")
            raise FootballDataError(
                f"football-data.org rate limit (429), reset={reset}s"
            )

        if response.status_code in {401, 403}:
            raise FootballDataError(
                f"football-data.org yetki hatası ({response.status_code})."
            )

        response.raise_for_status()
        return response.json()

    def get_standings(self) -> list[dict[str, Any]]:
        try:
            return self._get(
                f"/competitions/{COMPETITION_CODE}/standings"
            ).get("standings", [])
        except requests.HTTPError as exc:
            response = getattr(exc, "response", None)
            if response is not None and response.status_code == 404:
                print(
                    "⚠️ football-data.org CL standings mevcut değil (404). "
                    "Standings atlanacak; analiz devam edecek."
                )
                return []
            raise

    def get_team_matches(
        self,
        team_id: int,
        before: datetime,
        days_back: int = 90,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        start = (before.date() - timedelta(days=days_back)).isoformat()
        end = before.date().isoformat()

        data = self._get(
            f"/teams/{team_id}/matches",
            params={
                "dateFrom": start,
                "dateTo": end,
                "status": "FINISHED",
                "limit": limit,
            },
        )

        matches = data.get("matches", [])
        matches.sort(key=lambda item: item.get("utcDate", ""), reverse=True)
        return matches[:limit]


class FotMobError(RuntimeError):
    pass


class FotMobClient:
    """FotMob fallback for confirmed starting XIs. No API key required."""

    def __init__(self) -> None:
        self._matches_cache: dict[str, list[dict[str, Any]]] = {}

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        response = requests.get(
            f"{FOTMOB_BASE_URL}{path}",
            params=params or {},
            headers={"User-Agent": "Mozilla/5.0 (compatible; CLTahmin/2026)"},
            timeout=FOTMOB_REQUEST_TIMEOUT,
        )
        if response.status_code != 200:
            raise FotMobError(
                f"FotMob HTTP hatası ({response.status_code}), endpoint={path}."
            )
        try:
            return response.json()
        except ValueError as error:
            raise FotMobError(
                f"FotMob JSON yanıtı okunamadı, endpoint={path}."
            ) from error

    def get_matches_by_date(self, date: str) -> list[dict[str, Any]]:
        if date in self._matches_cache:
            return self._matches_cache[date]
        data = self._get("/matches", params={"date": date.replace("-", "")})
        matches: list[dict[str, Any]] = []
        for league in data.get("leagues", []) or []:
            matches.extend(league.get("matches", []) or [])
        self._matches_cache[date] = matches
        return matches

    def find_match(
        self,
        home_team: str,
        away_team: str,
        kickoff_utc: datetime,
    ) -> dict[str, Any] | None:
        # FotMob groups fixtures by calendar day; UTC/local boundaries can differ.
        # Query neighbouring days only if the kickoff day's search finds no match.
        if kickoff_utc.tzinfo is None:
            kickoff_utc = kickoff_utc.replace(tzinfo=timezone.utc)
        kickoff_utc = kickoff_utc.astimezone(timezone.utc)
        best_match = None
        best_diff = float("inf")
        for offset in (0, -1, 1):
            date = (kickoff_utc.date() + timedelta(days=offset)).isoformat()
            matches = self.get_matches_by_date(date)
            for match in matches:
                home_name = (match.get("home") or {}).get("name", "")
                away_name = (match.get("away") or {}).get("name", "")
                if not (_team_names_match(home_team, home_name)
                        and _team_names_match(away_team, away_name)):
                    continue
                utc_value = (match.get("status") or {}).get("utcTime")
                if not utc_value:
                    continue
                try:
                    match_dt = datetime.fromisoformat(utc_value.replace("Z", "+00:00"))
                    if match_dt.tzinfo is None:
                        continue
                    diff = abs((match_dt.astimezone(timezone.utc) - kickoff_utc).total_seconds())
                except (TypeError, ValueError):
                    continue
                if diff <= 90 * 60 and diff < best_diff:
                    best_match, best_diff = match, diff
            if best_match is not None:
                break
        return best_match

    @staticmethod
    def _normalize_players(raw: Any) -> list[dict[str, Any]]:
        """Normalize the current starters[] and the older player-wrapped format."""
        if isinstance(raw, dict):
            raw = raw.get("starters") or raw.get("players") or []
        if not isinstance(raw, list):
            return []
        result: list[dict[str, Any]] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            player = item.get("player") if isinstance(item.get("player"), dict) else item
            name = str(player.get("name") or player.get("playerName") or "").strip()
            if not name:
                continue
            result.append({
                "id": player.get("id") or player.get("playerId"),
                "name": name,
                "number": player.get("shirtNumber") or player.get("number"),
                "pos": player.get("position") or player.get("positionId") or player.get("pos"),
                "grid": player.get("grid"),
            })
        # Never silently slice a bench/mixed squad to its first 11 players.
        return result

    @staticmethod
    def _extract_lineup_teams(lineup: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        # Current FotMob payload: content.lineup.homeTeam/awayTeam.starters[].
        home, away = lineup.get("homeTeam"), lineup.get("awayTeam")
        if isinstance(home, dict) and isinstance(away, dict):
            return home, away
        # Legacy compatibility: content.lineup.lineups[] with teamId.
        teams = lineup.get("lineups")
        if isinstance(teams, list):
            found = [item for item in teams if isinstance(item, dict)]
            if len(found) >= 2:
                return found[0], found[1]
        return {}, {}

    def get_match_lineup_options(
        self,
        home_team: str,
        away_team: str,
        kickoff_utc: datetime,
    ) -> dict[str, Any]:
        """Only classify source-labelled XIs; never promote a projection to official."""
        empty = {"official": None, "predicted": None, "reason": "MATCH_NOT_FOUND"}
        match = self.find_match(home_team, away_team, kickoff_utc)
        if not match:
            print(f"⚠️ FotMob maçı bulunamadı: {home_team} - {away_team}")
            return empty
        match_id = match.get("id")
        if match_id is None:
            return {**empty, "reason": "MATCH_ID_MISSING"}
        data = self._get("/matchDetails", params={"matchId": match_id})
        content = data.get("content") if isinstance(data.get("content"), dict) else {}
        lineup = content.get("lineup") if isinstance(content.get("lineup"), dict) else {}
        if not lineup:
            return {"official": None, "predicted": None, "reason": "LINEUP_NOT_AVAILABLE"}

        expected_home = str((match.get("home") or {}).get("id") or "")
        expected_away = str((match.get("away") or {}).get("id") or "")
        home, away = self._extract_lineup_teams(lineup)
        if not home or not away or not expected_home or not expected_away:
            return {"official": None, "predicted": None, "reason": "TEAM_ID_NOT_VERIFIED"}
        actual_home = str(home.get("teamId") or home.get("id") or "")
        actual_away = str(away.get("teamId") or away.get("id") or "")
        # Legacy lineups[] may arrive in a different order; match by IDs.
        teams = {actual_home: home, actual_away: away}
        if expected_home not in teams or expected_away not in teams or expected_home == expected_away:
            return {"official": None, "predicted": None, "reason": "TEAM_ID_MISMATCH"}
        home, away = teams[expected_home], teams[expected_away]

        home_xi = self._normalize_players(home.get("starters") or home.get("startXI") or home.get("players") or [])
        away_xi = self._normalize_players(away.get("starters") or away.get("startXI") or away.get("players") or [])
        def complete(players):
            return len(players) == 11 and len({p["name"].casefold() for p in players}) == 11
        home_xi = home_xi if complete(home_xi) else []
        away_xi = away_xi if complete(away_xi) else []
        if not home_xi and not away_xi:
            return {"official": None, "predicted": None, "reason": "NO_VALID_STARTERS"}

        lineup_type = str(lineup.get("lineupType") or "").casefold()
        explicitly_unconfirmed = lineup.get("confirmed") is False or lineup.get("isVerified") is False
        projected = lineup_type in {"predicted", "probable", "expected"}
        official = ((lineup.get("confirmed") is True or lineup.get("isVerified") is True
                    or lineup_type in {"standard", "official", "confirmed"})
                    and not explicitly_unconfirmed and not projected)
        if not official and not projected:
            return {"official": None, "predicted": None, "reason": "LINEUP_TYPE_UNVERIFIED"}
        if explicitly_unconfirmed and not projected:
            return {"official": None, "predicted": None, "reason": "LINEUP_NOT_CONFIRMED"}
        if explicitly_unconfirmed:
            official = False
        result = {
            "status": "ANNOUNCED" if home_xi and away_xi else "PARTIAL",
            "home": home_xi,
            "away": away_xi,
            "home_formation": home.get("formation"),
            "away_formation": away.get("formation"),
            "source": "FotMob",
            "match_id": match_id,
        }
        if projected and not official:
            # This is an explicit match-specific projection, never official.
            result["status"] = "PREDICTED" if home_xi and away_xi else "PARTIAL_PREDICTED"
            source_url = f"https://www.fotmob.com/api/data/matchDetails?matchId={match_id}"
            for side in ("home", "away"):
                for player in result[side]:
                    player.update({
                        "current_club_confirmed": True,  # Listed for this fixture's verified team ID.
                        "unavailable": False,  # Provider projects player as available; not injury-verified.
                        "source_url": source_url,
                        "lineup_source": "FOTMOB_PREDICTED",
                        "availability_verified": False,
                    })
            return {"official": None, "predicted": result, "reason": "PREDICTED"}
        return {"official": result, "predicted": None, "reason": "OFFICIAL"}

    def get_match_official_xi(
        self,
        home_team: str,
        away_team: str,
        kickoff_utc: datetime,
    ) -> dict[str, Any] | None:
        options = self.get_match_lineup_options(home_team, away_team, kickoff_utc)
        if options["official"] is None and options["reason"] != "MATCH_NOT_FOUND":
            print(f"XI_SOURCE | FotMob | {home_team} - {away_team} | {options['reason']}", flush=True)
        return options["official"]

    def get_match_predicted_xi(
        self,
        home_team: str,
        away_team: str,
        kickoff_utc: datetime,
    ) -> dict[str, Any] | None:
        options = self.get_match_lineup_options(home_team, away_team, kickoff_utc)
        if options["predicted"] is None and options["reason"] != "MATCH_NOT_FOUND":
            print(f"XI_SOURCE | FotMob probable | {home_team} - {away_team} | {options['reason']}", flush=True)
        return options["predicted"]


class ESPNError(RuntimeError):
    pass


class UEFAError(RuntimeError):
    pass


class UEFAClient:
    """Official UEFA match-center lineup lookup using its public web endpoint."""

    def __init__(self, cache: dict[str, Any] | None = None, save=None) -> None:
        self.cache = cache if isinstance(cache, dict) else {}
        self.save = save

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        response = requests.get(
            f"{UEFA_BASE_URL}{path}",
            params=params or {},
            headers={"User-Agent": "Mozilla/5.0 (compatible; CLTahmin/2026)",
                     "Accept": "application/json"},
            timeout=UEFA_REQUEST_TIMEOUT,
        )
        if response.status_code != 200:
            raise UEFAError(f"UEFA HTTP hatası ({response.status_code}), endpoint={path}.")
        try:
            return response.json()
        except ValueError as error:
            raise UEFAError(f"UEFA JSON yanıtı okunamadı, endpoint={path}.") from error

    @staticmethod
    def _team_name(team: Any) -> str:
        if not isinstance(team, dict):
            return ""
        if team.get("internationalName"):
            return str(team["internationalName"])
        translations = team.get("translations")
        if isinstance(translations, dict):
            for key in ("displayName", "displayOfficialName"):
                names = translations.get(key)
                if isinstance(names, dict):
                    for language in ("EN", "GB", "US"):
                        if names.get(language):
                            return str(names[language])
                    if names:
                        return str(next(iter(names.values())))
        return str(team.get("teamCode") or "")

    @staticmethod
    def _kickoff(match: dict[str, Any]) -> datetime | None:
        time_data = match.get("kickOffTime")
        if not isinstance(time_data, dict):
            return None
        value = time_data.get("dateTime")
        try:
            if value:
                parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
                if parsed.tzinfo is not None:
                    return parsed.astimezone(timezone.utc)
            date = time_data.get("date")
            offset = time_data.get("utcOffsetInHours")
            if date and offset is not None:
                from datetime import timedelta
                local = datetime.fromisoformat(str(date))
                return (local - timedelta(hours=float(offset))).replace(tzinfo=timezone.utc)
        except (TypeError, ValueError, OverflowError):
            return None
        return None

    def _season_matches(self, season_year: int) -> list[dict[str, Any]]:
        key = f"uefa_cl_matches_{season_year}"
        now = time.time()
        entry = self.cache.get(key)
        cached_matches = (entry.get("data") or {}).get("matches") if isinstance(entry, dict) else None
        if isinstance(entry, dict) and isinstance(entry.get("at"), (int, float)) \
                and isinstance(cached_matches, list) and 0 <= now - entry["at"] < 900:
            return cached_matches

        matches: list[dict[str, Any]] = []
        page_size = 100
        for offset in range(0, 1000, page_size):
            data = self._get("/matches", params={
                "competitionId": str(UEFA_CL_COMPETITION_ID),
                "seasonYear": str(season_year),
                "limit": str(page_size),
                "offset": str(offset),
            })
            page = data.get("matches") if isinstance(data, dict) else data
            if not isinstance(page, list):
                raise UEFAError("UEFA maç listesi şeması geçersiz, endpoint=/matches.")
            matches.extend(item for item in page if isinstance(item, dict))
            if len(page) < page_size:
                break
        self.cache[key] = {"at": now, "data": {"matches": matches}}
        if callable(self.save):
            self.save()
        return matches

    def find_match(self, home_team: str, away_team: str, kickoff_utc: datetime) -> dict[str, Any] | None:
        if kickoff_utc.tzinfo is None:
            kickoff_utc = kickoff_utc.replace(tzinfo=timezone.utc)
        kickoff_utc = kickoff_utc.astimezone(timezone.utc)
        season_year = kickoff_utc.year if kickoff_utc.month >= 7 else kickoff_utc.year - 1
        candidates = []
        for match in self._season_matches(season_year):
            home = match.get("homeTeam")
            away = match.get("awayTeam")
            if not isinstance(home, dict) or not isinstance(away, dict):
                continue
            if not (_team_names_match(home_team, self._team_name(home))
                    and _team_names_match(away_team, self._team_name(away))):
                continue
            event_time = self._kickoff(match)
            if event_time is None:
                continue
            difference = abs((event_time - kickoff_utc).total_seconds())
            if difference <= 90 * 60 and match.get("id"):
                candidates.append((difference, match))
        return min(candidates, key=lambda item: item[0])[1] if candidates else None

    @staticmethod
    def _players(team_lineup: Any) -> list[dict[str, Any]]:
        if not isinstance(team_lineup, dict) or not isinstance(team_lineup.get("field"), list):
            return []
        players = []
        for entry in team_lineup["field"]:
            if not isinstance(entry, dict):
                continue
            player = entry.get("player") if isinstance(entry.get("player"), dict) else {}
            name = str(player.get("internationalName") or "").strip()
            if not name:
                translations = player.get("translations")
                names = translations.get("name") if isinstance(translations, dict) else None
                if isinstance(names, dict):
                    name = str(names.get("EN") or next(iter(names.values()), "")).strip()
            if not name:
                continue
            players.append({
                "id": player.get("id"),
                "name": name,
                "number": entry.get("jerseyNumber"),
                "pos": player.get("fieldPosition"),
            })
        if len(players) != 11 or len({player["name"].casefold() for player in players}) != 11:
            return []
        return players

    def get_match_official_xi(self, home_team: str, away_team: str,
                              kickoff_utc: datetime) -> dict[str, Any] | None:
        match = self.find_match(home_team, away_team, kickoff_utc)
        if not match:
            return None
        match_id = str(match["id"])
        data = self._get(f"/matches/{match_id}/lineups")
        if not isinstance(data, dict) or data.get("lineupStatus") not in {
            "AVAILABLE", "TACTICAL_AVAILABLE",
        }:
            return None
        home = self._players(data.get("homeTeam"))
        away = self._players(data.get("awayTeam"))
        if not home and not away:
            return None
        return {
            "status": "ANNOUNCED" if len(home) == len(away) == 11 else "PARTIAL",
            "home": home,
            "away": away,
            "source": "UEFA",
            "match_id": match_id,
        }


class ESPNClient:
    """Best-effort, keyless UEFA Champions League lineup fallback via ESPN."""

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        response = requests.get(
            f"{ESPN_BASE_URL}{path}",
            params=params or {},
            headers={"User-Agent": "Mozilla/5.0 (compatible; CLTahmin/2026)"},
            timeout=ESPN_REQUEST_TIMEOUT,
        )
        if response.status_code != 200:
            raise ESPNError(f"ESPN HTTP hatası ({response.status_code}), endpoint={path}.")
        try:
            data = response.json()
        except ValueError as error:
            raise ESPNError(f"ESPN JSON yanıtı okunamadı, endpoint={path}.") from error
        if not isinstance(data, dict):
            raise ESPNError(f"ESPN JSON şeması geçersiz, endpoint={path}.")
        return data

    def _scoreboard(self, date: str) -> list[dict[str, Any]]:
        now = time.monotonic()
        cached = _ESPN_SCOREBOARD_CACHE.get(date)
        if cached and 0 <= now - cached[0] < 180:
            return cached[1]
        data = self._get("/scoreboard", params={"dates": date.replace("-", "")})
        events = data.get("events")
        if not isinstance(events, list):
            events = []
        _ESPN_SCOREBOARD_CACHE[date] = (now, events)
        return events

    @staticmethod
    def _competitors(event: dict[str, Any]) -> list[dict[str, Any]]:
        competitions = event.get("competitions") or []
        if competitions and isinstance(competitions[0], dict):
            competitors = competitions[0].get("competitors")
            if isinstance(competitors, list):
                return [item for item in competitors if isinstance(item, dict)]
        competitors = event.get("competitors")
        return [item for item in competitors if isinstance(item, dict)] if isinstance(competitors, list) else []

    @staticmethod
    def _team_name(team: Any) -> str:
        if not isinstance(team, dict):
            return ""
        return str(team.get("displayName") or team.get("name") or "")

    def find_match(
        self,
        home_team: str,
        away_team: str,
        kickoff_utc: datetime,
    ) -> dict[str, Any] | None:
        if kickoff_utc.tzinfo is None:
            kickoff_utc = kickoff_utc.replace(tzinfo=timezone.utc)
        kickoff_utc = kickoff_utc.astimezone(timezone.utc)
        for offset in (0, -1, 1):
            date = (kickoff_utc.date() + timedelta(days=offset)).isoformat()
            for event in self._scoreboard(date):
                competitors = self._competitors(event)
                home = next((c for c in competitors if c.get("homeAway") == "home"), None)
                away = next((c for c in competitors if c.get("homeAway") == "away"), None)
                if not home or not away:
                    continue
                if not (
                    _team_names_match(home_team, self._team_name(home.get("team")))
                    and _team_names_match(away_team, self._team_name(away.get("team")))
                ):
                    continue
                value = event.get("date")
                try:
                    event_time = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
                    if event_time.tzinfo is None:
                        continue
                    if abs((event_time.astimezone(timezone.utc) - kickoff_utc).total_seconds()) > 90 * 60:
                        continue
                except (TypeError, ValueError):
                    continue
                return {
                    "id": str(event.get("id") or ""),
                    "home": home,
                    "away": away,
                    "date": value,
                }
        return None

    @staticmethod
    def _starter_list(roster_group: Any) -> tuple[list[dict[str, Any]], str | None]:
        if not isinstance(roster_group, dict) or not isinstance(roster_group.get("roster"), list):
            return [], None
        players = []
        for item in roster_group["roster"]:
            if not isinstance(item, dict) or item.get("starter") is not True:
                continue
            athlete = item.get("athlete") if isinstance(item.get("athlete"), dict) else {}
            name = str(athlete.get("displayName") or athlete.get("fullName") or "").strip()
            if not name:
                continue
            position = item.get("position") if isinstance(item.get("position"), dict) else {}
            players.append({
                "id": athlete.get("id"),
                "name": name,
                "number": item.get("jersey"),
                "pos": position.get("abbreviation") or position.get("name"),
                "grid": item.get("formationPlace"),
            })
        if len(players) != 11 or len({p["name"].casefold() for p in players}) != 11:
            return [], None
        team = roster_group.get("team") if isinstance(roster_group.get("team"), dict) else {}
        return players, str(team.get("id")) if team.get("id") is not None else None

    def get_match_official_xi(
        self,
        home_team: str,
        away_team: str,
        kickoff_utc: datetime,
    ) -> dict[str, Any] | None:
        event = self.find_match(home_team, away_team, kickoff_utc)
        if not event or not event["id"]:
            return None
        summary = self._get("/summary", params={"event": event["id"]})
        rosters = summary.get("rosters")
        if not isinstance(rosters, list) or len(rosters) < 2:
            return None

        home_id = str((event.get("home", {}).get("team") or {}).get("id") or "")
        away_id = str((event.get("away", {}).get("team") or {}).get("id") or "")
        mapped: dict[str, list[dict[str, Any]]] = {}
        for group in rosters[:2]:
            players, team_id = self._starter_list(group)
            if not players:
                continue
            group_team = group.get("team") if isinstance(group, dict) and isinstance(group.get("team"), dict) else {}
            name = self._team_name(group_team)
            if name and _team_names_match(home_team, name):
                mapped["home"] = players
            elif name and _team_names_match(away_team, name):
                mapped["away"] = players
            elif team_id and team_id == home_id:
                mapped["home"] = players
            elif team_id and team_id == away_id:
                mapped["away"] = players
            # Fail closed if ESPN omitted roster-team identity. Roster ordering
            # alone is not enough to assign players to a team's XI.

        if not mapped:
            return None
        return {
            "status": "ANNOUNCED" if len(mapped.get("home", [])) == 11
            and len(mapped.get("away", [])) == 11 else "PARTIAL",
            "home": mapped.get("home", []),
            "away": mapped.get("away", []),
            "source": "ESPN",
            "match_id": event["id"],
        }


class APIFootballClient:
    """
    API-Football ikinci veri kaynağı.
    Ana kullanım: resmi ilk 11, formation.
    Maç keşfi football-data.org üzerinden devam eder.
    """

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key or os.environ.get("API_FOOTBALL_KEY", "")
        if not self.api_key:
            raise APIFootballError("API_FOOTBALL_KEY eksik.")

        self._fixtures_cache: dict[str, list[dict[str, Any]]] = {}

    def _get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        response = requests.get(
            f"{API_FOOTBALL_BASE_URL}{path}",
            headers={"x-apisports-key": self.api_key},
            params=params or {},
            timeout=API_FOOTBALL_REQUEST_TIMEOUT,
        )

        if response.status_code == 429:
            raise APIFootballError("API-Football rate limit (429).")

        if response.status_code in {401, 403}:
            raise APIFootballError(
                f"API-Football yetki/API key hatası ({response.status_code})."
            )

        response.raise_for_status()
        data = response.json()

        errors = data.get("errors")
        if errors:
            if isinstance(errors, dict):
                error_text = "; ".join(
                    f"{key}: {value}" for key, value in errors.items()
                )
            else:
                error_text = str(errors)
            raise APIFootballError(f"API-Football API hatası: {error_text}")

        return data

    def get_fixtures_by_date(self, date: str) -> list[dict[str, Any]]:
        if date in self._fixtures_cache:
            return self._fixtures_cache[date]

        data = self._get(
            "/fixtures",
            params={
                "league": API_FOOTBALL_CL_LEAGUE_ID,
                "season": int(os.getenv("SEASON_START", "2026")),
                "date": date,
            },
        )

        fixtures = data.get("response", [])
        self._fixtures_cache[date] = fixtures
        return fixtures

    def find_fixture(
        self,
        home_team: str,
        away_team: str,
        kickoff: datetime,
    ) -> dict[str, Any] | None:
        if kickoff.tzinfo is None:
            kickoff = kickoff.replace(tzinfo=timezone.utc)
        kickoff = kickoff.astimezone(timezone.utc)
        best_match = None
        best_diff = float("inf")
        for offset in (0, -1, 1):
            date = (kickoff.date() + timedelta(days=offset)).isoformat()
            fixtures = self.get_fixtures_by_date(date)
            for fixture in fixtures:
                teams = fixture.get("teams") or {}
                api_home = (teams.get("home") or {}).get("name", "")
                api_away = (teams.get("away") or {}).get("name", "")
                if not (_team_names_match(home_team, api_home)
                        and _team_names_match(away_team, api_away)):
                    continue
                fixture_date = (fixture.get("fixture") or {}).get("date")
                if not fixture_date:
                    continue
                try:
                    fixture_dt = datetime.fromisoformat(fixture_date.replace("Z", "+00:00"))
                    if fixture_dt.tzinfo is None:
                        continue
                    diff = abs((fixture_dt.astimezone(timezone.utc) - kickoff).total_seconds())
                except (TypeError, ValueError):
                    continue
                if diff <= 120 * 60 and diff < best_diff:
                    best_match, best_diff = fixture, diff
            if best_match is not None:
                break
        return best_match

    def get_lineups(self, fixture_id: int) -> list[dict[str, Any]]:
        data = self._get(
            "/fixtures/lineups",
            params={"fixture": fixture_id},
        )
        return data.get("response", [])

    def get_match_official_xi(
        self,
        home_team: str,
        away_team: str,
        kickoff_utc: datetime,
    ) -> dict[str, Any] | None:
        fixture = self.find_fixture(home_team, away_team, kickoff_utc)

        if not fixture:
            print(
                f"⚠️ API-Football fixture bulunamadı: {home_team} - {away_team}"
            )
            return None

        fixture_data = fixture.get("fixture", {})
        fixture_id = fixture_data.get("id")
        if fixture_id is None:
            return None

        lineups = self.get_lineups(int(fixture_id))

        home_api_name = (
            fixture.get("teams", {}).get("home", {}).get("name", home_team)
        )
        away_api_name = (
            fixture.get("teams", {}).get("away", {}).get("name", away_team)
        )

        home_xi: list[dict[str, Any]] = []
        away_xi: list[dict[str, Any]] = []
        home_formation = None
        away_formation = None

        for lineup in lineups:
            team = lineup.get("team", {})
            team_id = team.get("id")
            team_name = team.get("name", "")

            start_xi = lineup.get("startXI") or []
            players = []

            for item in start_xi:
                player = item.get("player", {})
                players.append(
                    {
                        "id": player.get("id"),
                        "name": player.get("name"),
                        "number": player.get("number"),
                        "pos": player.get("pos"),
                        "grid": player.get("grid"),
                    }
                )

            if _team_names_match(team_name, home_api_name):
                home_xi = players
                home_formation = lineup.get("formation")
            elif _team_names_match(team_name, away_api_name):
                away_xi = players
                away_formation = lineup.get("formation")
            elif team_id == (
                fixture.get("teams", {}).get("home", {}).get("id")
            ):
                home_xi = players
                home_formation = lineup.get("formation")
            elif team_id == (
                fixture.get("teams", {}).get("away", {}).get("id")
            ):
                away_xi = players
                away_formation = lineup.get("formation")

        confirmed_home = home_xi if len(home_xi) == 11 else []
        confirmed_away = away_xi if len(away_xi) == 11 else []
        if confirmed_home or confirmed_away:
            return {
                "status": "ANNOUNCED" if confirmed_home and confirmed_away else "PARTIAL",
                "home": confirmed_home,
                "away": confirmed_away,
                "home_formation": home_formation,
                "away_formation": away_formation,
                "source": "API-Football",
                "fixture_id": fixture_id,
            }

        print(
            f"⏳ API-Football XI henüz tam değil: "
            f"{home_team} - {away_team} "
            f"({len(home_xi)}/11 - {len(away_xi)}/11)"
        )
        return None


def parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def build_team_form(
    matches: list[dict[str, Any]],
    team_id: int,
    last_n: int = 5,
) -> dict[str, Any]:
    finished = []

    for match in matches:
        score = match.get("score", {}).get("fullTime", {})
        home = score.get("home")
        away = score.get("away")

        if home is None or away is None:
            continue

        is_home = match.get("homeTeam", {}).get("id") == team_id

        gf = home if is_home else away
        ga = away if is_home else home

        points = 3 if gf > ga else 1 if gf == ga else 0
        result = "W" if gf > ga else "D" if gf == ga else "L"

        finished.append(
            {
                "date": match.get("utcDate"),
                "competition": match.get("competition", {}).get("name"),
                "opponent": (
                    match.get("awayTeam", {}).get("name")
                    if is_home
                    else match.get("homeTeam", {}).get("name")
                ),
                "venue": "HOME" if is_home else "AWAY",
                "goals_for": gf,
                "goals_against": ga,
                "result": result,
                "points": points,
            }
        )

    finished = finished[:last_n]

    goals_for = sum(item["goals_for"] for item in finished)
    goals_against = sum(item["goals_against"] for item in finished)
    points = sum(item["points"] for item in finished)

    return {
        "matches": finished,
        "last_5": "-".join(item["result"] for item in finished) or "N/A",
        "points_last_5": points,
        "goals_for_last_5": goals_for,
        "goals_against_last_5": goals_against,
        "avg_goals_for": (
            round(goals_for / len(finished), 2) if finished else None
        ),
        "avg_goals_against": (
            round(goals_against / len(finished), 2) if finished else None
        ),
    }
