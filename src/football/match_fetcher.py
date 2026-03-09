"""
Match Fetcher – football-data.org v4 entegrasyonu.

Resmi, yasal ve ücretsiz REST API.
API anahtarı: https://www.football-data.org/client/register adresinden alınır.
Ücretsiz plan: dakikada 10 istek, temel ligler dahil.
Header: X-Auth-Token: <API_KEY>
"""

import requests
from datetime import datetime, timedelta
from typing import Optional
from ..utils.logger import get_logger


BASE_URL = "https://api.football-data.org/v4"

# Ücretsiz planda erişilebilen ligler (kod → ad)
FREE_COMPETITIONS = {
    "CL":  "UEFA Champions League",
    "PL":  "Premier League",
    "BL1": "Bundesliga",
    "SA":  "Serie A",
    "PD":  "La Liga",
    "FL1": "Ligue 1",
    "DED": "Eredivisie",
    "PPL": "Primeira Liga",
    "ELC": "Championship",
    "BSA": "Série A Brasil",
    "EC":  "European Championship",
    "WC":  "FIFA World Cup",
}

# Ücretli planlarda ek ligler
PAID_COMPETITIONS = {
    "SB":  "Süper Lig",
    "GL":  "Super League Greece",
    "CLI": "Copa Libertadores",
    "CSA": "Copa Sudamericana",
}


class MatchFetcher:
    """
    football-data.org üzerinden yaklaşan maçları çeker.
    Sadece CSV'deki takımlarla eşleşenleri döndürür.
    """

    def __init__(self, api_key: str):
        self.api_key = api_key.strip()
        self.session = requests.Session()
        self.session.headers.update({
            "X-Auth-Token": self.api_key,
            "Accept": "application/json",
        })
        self.logger = get_logger("match-fetcher")

    # ── API yardımcıları ──────────────────────────────────────────────────────

    def _get(self, endpoint: str, params: dict = None) -> Optional[dict]:
        """GET isteği gönder ve JSON döndür."""
        try:
            resp = self.session.get(
                f"{BASE_URL}/{endpoint}",
                params=params or {},
                timeout=15,
            )
            if resp.status_code == 429:
                self.logger.warning("Rate limit aşıldı (dakikada 10 istek). Lütfen bekleyin.")
                return None
            if resp.status_code == 403:
                self.logger.error("Geçersiz API anahtarı veya ücretli plan gerekiyor.")
                return None
            resp.raise_for_status()
            return resp.json()
        except requests.exceptions.ConnectionError:
            self.logger.error("İnternet bağlantısı yok.")
            return None
        except requests.exceptions.RequestException as e:
            self.logger.error(f"İstek hatası: {e}")
            return None

    # ── API Anahtarı Kontrolü ─────────────────────────────────────────────────

    def check_api_key(self) -> dict:
        """API anahtarını doğrula ve hesap bilgilerini döndür."""
        data = self._get("competitions", {"plan": "TIER_ONE"})
        if data is None:
            return {
                "valid": False,
                "message": "Bağlantı kurulamadı veya geçersiz API anahtarı.",
            }
        competitions = data.get("competitions", [])
        return {
            "valid": True,
            "competition_count": len(competitions),
            "message": f"Bağlantı başarılı – {len(competitions)} lig erişilebilir",
        }

    # ── Yaklaşan Maçlar ───────────────────────────────────────────────────────

    def fetch_upcoming(
        self,
        known_teams: list[str],
        days_ahead: int = 7,
        competition_codes: list[str] = None,
    ) -> list[dict]:
        """
        Önümüzdeki N gün içindeki maçları çek.
        Sadece CSV'deki known_teams'i içeren maçları döndür.

        Returns:
            [{"date", "home", "away", "league", "competition_code", "match_id"}, ...]
        """
        codes = competition_codes or list(FREE_COMPETITIONS.keys())
        known_lower = {t.lower(): t for t in known_teams}

        today    = datetime.now().date()
        end_date = today + timedelta(days=days_ahead)

        results = []

        for code in codes:
            data = self._get(
                f"competitions/{code}/matches",
                {
                    "status":    "SCHEDULED",
                    "dateFrom":  str(today),
                    "dateTo":    str(end_date),
                },
            )
            if not data:
                continue

            for match in data.get("matches", []):
                home_api = match["homeTeam"].get("name") or match["homeTeam"].get("shortName", "")
                away_api = match["awayTeam"].get("name") or match["awayTeam"].get("shortName", "")

                home_match = self._fuzzy_find(home_api, known_lower)
                away_match = self._fuzzy_find(away_api, known_lower)

                # Her ikisi de eşleşmeli VE farklı takımlar olmalı
                if not (home_match and away_match):
                    continue
                if home_match == away_match:
                    continue

                # Tarih formatla
                utc_str = match.get("utcDate", "")
                try:
                    dt = datetime.fromisoformat(utc_str.replace("Z", "+00:00"))
                    date_fmt = dt.strftime("%d.%m.%Y %H:%M")
                except Exception:
                    date_fmt = utc_str[:10]

                results.append({
                    "match_id":         match["id"],
                    "date":             date_fmt,
                    "home":             home_match,
                    "away":             away_match,
                    "home_api":         home_api,
                    "away_api":         away_api,
                    "league":           FREE_COMPETITIONS.get(code, code),
                    "competition_code": code,
                    "matchday":         match.get("matchday"),
                    "stage":            match.get("stage", ""),
                })

        results.sort(key=lambda x: x["date"])
        return results

    # ── Lig Sonuçları (geçmiş) ────────────────────────────────────────────────

    def fetch_recent_results(
        self,
        competition_code: str,
        days_back: int = 7,
    ) -> list[dict]:
        """Son N gündeki oynanan maçları çek (skor dahil)."""
        today     = datetime.now().date()
        from_date = today - timedelta(days=days_back)

        data = self._get(
            f"competitions/{competition_code}/matches",
            {
                "status":   "FINISHED",
                "dateFrom": str(from_date),
                "dateTo":   str(today),
            },
        )
        if not data:
            return []

        results = []
        for match in data.get("matches", []):
            score = match.get("score", {})
            ft    = score.get("fullTime", {})
            hg    = ft.get("home")
            ag    = ft.get("away")
            if hg is None or ag is None:
                continue

            results.append({
                "home":       match["homeTeam"].get("name", "?"),
                "away":       match["awayTeam"].get("name", "?"),
                "home_goals": hg,
                "away_goals": ag,
                "total":      hg + ag,
                "over25":     (hg + ag) > 2,
                "date":       match.get("utcDate", "")[:10],
                "league":     FREE_COMPETITIONS.get(competition_code, competition_code),
            })
        return results

    # ── Desteklenen Ligler ────────────────────────────────────────────────────

    @staticmethod
    def get_free_competitions() -> dict:
        """Ücretsiz erişilebilen ligleri döndür."""
        return FREE_COMPETITIONS

    @staticmethod
    def get_all_competitions() -> dict:
        return {**FREE_COMPETITIONS, **PAID_COMPETITIONS}

    # ── Fuzzy Eşleştirme ─────────────────────────────────────────────────────

    @staticmethod
    def _fuzzy_find(api_name: str, known_lower: dict) -> Optional[str]:
        """
        API'deki takım adını CSV'deki adla eşleştir.
        Kural sırası (önce daha kesin olanlar):
        1. Tam eşleşme
        2. Tam kelime içerme (iki yönlü, min 5 karakter)
        3. İlk kelime eşleşmesi (min 5 karakter)
        
        Kısa / belirsiz eşleşmeler REDDEDİLİR.
        """
        if not api_name:
            return None
        api_l = api_name.lower().strip()

        # 1. Tam eşleşme
        if api_l in known_lower:
            return known_lower[api_l]

        # 2. Güvenli içerme — her iki taraf da en az 5 karakter olmalı
        #    ve eşleşen parça toplam uzunluğun %60'ından fazlasını oluşturmalı
        for known, original in known_lower.items():
            if len(known) < 5 or len(api_l) < 5:
                continue
            # "club brugge" in "club brugge kv" → geçerli
            # "as" in "fc basel" → reddedilir (çok kısa)
            if known in api_l:
                ratio = len(known) / len(api_l)
                if ratio >= 0.6:
                    return original
            if api_l in known:
                ratio = len(api_l) / len(known)
                if ratio >= 0.6:
                    return original

        # 3. İlk kelime eşleşmesi — en az 5 karakter
        api_words = api_l.split()
        api_first = api_words[0] if api_words else ""
        if len(api_first) >= 5:
            for known, original in known_lower.items():
                known_first = known.split()[0] if known.split() else ""
                if api_first == known_first and len(known_first) >= 5:
                    return original

        return None
