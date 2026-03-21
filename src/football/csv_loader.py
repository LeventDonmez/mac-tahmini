"""
CSV Loader – Geçmiş maç verilerini okur.

Desteklenen formatlar:
  • football-data.co.uk  : Div, Date, HomeTeam, AwayTeam, FTHG, FTAG, FTR, ...
  • Özel format          : home_team, away_team, home_goals, away_goals, date
"""

import pandas as pd
from pathlib import Path
from typing import Optional
import chardet


# Olası sütun adı eşlemeleri (büyük/küçük harf duyarsız)
_COL_MAP = {
    # Hedef sütun → olası kaynak adları
    "date":       ["date", "tarih", "maç tarihi", "matchdate"],
    "home_team":  ["hometeam", "home_team", "home", "ev sahibi", "homeside", "localteam"],
    "away_team":  ["awayteam", "away_team", "away", "deplasman", "visitorteam", "awyside"],
    "home_goals": ["fthg", "home_goals", "hg", "homescore", "home_score", "score_home",
                   "h_score", "hscore", "hs", "full_time_home", "ft_home"],
    "away_goals": ["ftag", "away_goals", "ag", "awayscore", "away_score", "score_away",
                   "a_score", "ascore", "full_time_away", "ft_away"],
    # Opsiyonel: yarı skor
    "hthg":       ["hthg", "ht_h_score", "ht_home_goals"],
    "htag":       ["htag", "ht_a_score", "ht_away_goals"],
    # Opsiyonel: lig
    "league":     ["league", "div", "division", "competition", "lig"],
    # Opsiyonel: bahis oranları
    "odd_home":   ["h_bet", "b365h", "bwh", "odd_h", "home_odds"],
    "odd_draw":   ["x_bet", "b365d", "bwd", "odd_x", "draw_odds"],
    "odd_away":   ["a_bet", "b365a", "bwa", "odd_a", "away_odds"],
    # Opsiyonel: zaten hesaplanmış over/under
    "over25_raw": ["over_2.5", "over25", "o25", "over_2_5"],
    "over35_raw": ["over_3.5", "over35", "o35", "over_3_5"],
}


def _detect_col(df_cols: list, candidates: list) -> Optional[str]:
    """DataFrame sütunları içinde eşleşen adı döndürür."""
    normalized = {c.lower().replace(" ", "_"): c for c in df_cols}
    for cand in candidates:
        if cand.lower().replace(" ", "_") in normalized:
            return normalized[cand.lower().replace(" ", "_")]
    return None


class CSVLoader:
    """
    Bir veya birden fazla CSV dosyasını yükler ve
    normalize edilmiş tek bir DataFrame döndürür.
    """

    def __init__(self):
        self._df: Optional[pd.DataFrame] = None
        self._files_loaded: list[str] = []
        self._errors: list[str] = []

    # ── Yükleme ───────────────────────────────────────────────────────────────

    def load(self, paths: list[str]) -> dict:
        """
        CSV dosyalarını yükle.

        Returns:
            {
              "success": bool,
              "total_matches": int,
              "teams": list[str],
              "leagues": list[str],
              "seasons": list,
              "errors": list[str]
            }
        """
        frames = []
        self._errors = []

        for path in paths:
            result = self._load_single(path)
            if result is not None:
                frames.append(result)
                self._files_loaded.append(path)
            else:
                self._errors.append(f"Okunamadı: {Path(path).name}")

        if not frames:
            return {"success": False, "errors": self._errors,
                    "total_matches": 0, "teams": [], "leagues": [], "seasons": []}

        self._df = pd.concat(frames, ignore_index=True)
        self._df = self._df.drop_duplicates(
            subset=["date", "home_team", "away_team"], keep="last"
        )
        # 2020 öncesi verileri kullanma
        if "date" in self._df.columns and not self._df["date"].isna().all():
            cutoff = pd.Timestamp("2020-01-01")
            self._df = self._df[
                self._df["date"].notna() & (self._df["date"] >= cutoff)
            ].copy()
        self._df = self._df.sort_values("date").reset_index(drop=True)

        return {
            "success": True,
            "total_matches": len(self._df),
            "teams": sorted(self._all_teams()),
            "leagues": sorted(self._df["league"].dropna().unique().tolist()),
            "seasons": sorted(self._df["season"].dropna().unique().tolist()),
            "errors": self._errors,
        }

    def _load_single(self, path: str) -> Optional[pd.DataFrame]:
        """Tek bir CSV'yi yükle ve normalize et."""
        try:
            # Encoding tespiti — büyük dosyalarda ilk 1k bayt ASCII görünebilir,
            # bu yüzden daha fazla bayt okuyoruz.
            with open(path, "rb") as fh:
                sample = fh.read(200_000)   # 200 KB yeterli
            detected = chardet.detect(sample)["encoding"] or "utf-8"

            # Fallback sırası: tespit edilen → utf-8 → latin-1 (her dosyayı açar)
            encodings_to_try = list(dict.fromkeys([detected, "utf-8", "utf-8-sig", "latin-1", "cp1252"]))

            df = None
            enc_used = None
            for enc in encodings_to_try:
                try:
                    df = pd.read_csv(path, encoding=enc, on_bad_lines="skip", low_memory=False)
                    enc_used = enc
                    break
                except (UnicodeDecodeError, LookupError):
                    continue

            if df is None:
                self._errors.append(f"{Path(path).name}: Encoding çözümlenemedi.")
                return None
            df.columns = df.columns.str.strip()

            # Sütun eşleştir
            mapping = {}
            for target, candidates in _COL_MAP.items():
                found = _detect_col(df.columns.tolist(), candidates)
                if found:
                    mapping[found] = target

            df = df.rename(columns=mapping)

            # Zorunlu sütunlar
            required = ["home_team", "away_team", "home_goals", "away_goals"]
            missing = [c for c in required if c not in df.columns]
            if missing:
                self._errors.append(
                    f"{Path(path).name}: Sütun bulunamadı: {missing}"
                )
                return None

            # Gol sütunlarını sayıya çevir
            df["home_goals"] = pd.to_numeric(df["home_goals"], errors="coerce")
            df["away_goals"] = pd.to_numeric(df["away_goals"], errors="coerce")
            df = df.dropna(subset=["home_goals", "away_goals"])
            df["home_goals"] = df["home_goals"].astype(int)
            df["away_goals"] = df["away_goals"].astype(int)

            # Tarih sütunu
            if "date" in df.columns:
                df["date"] = pd.to_datetime(df["date"], dayfirst=True, errors="coerce")
            else:
                df["date"] = pd.NaT

            # Toplam gol & over/under
            df["total_goals"] = df["home_goals"] + df["away_goals"]
            df["over25"] = df["total_goals"] > 2
            df["over15"] = df["total_goals"] > 1
            df["over35"] = df["total_goals"] > 3

            # Eğer CSV'de zaten over25 sütunu varsa (True/False) kullan
            if "over25_raw" in df.columns:
                raw = df["over25_raw"]
                # True/False string veya bool olabilir
                if raw.dtype == object:
                    raw = raw.astype(str).str.lower().map({"true": True, "false": False})
                df["over25"] = raw.fillna(df["over25"]).astype(bool)

            # Bahis oranlarını say türüne çevir (varsa)
            for col in ["odd_home", "odd_draw", "odd_away"]:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")

            # Lig / sezon bilgisi
            stem = Path(path).stem
            if "league" not in df.columns:
                df["league"] = stem
            else:
                df["league"] = df["league"].astype(str).str.strip().str.lower()
            if "season" not in df.columns:
                df["season"] = self._guess_season(stem, df)

            # Temizle
            df["home_team"] = df["home_team"].astype(str).str.strip()
            df["away_team"] = df["away_team"].astype(str).str.strip()

            return df

        except Exception as e:
            self._errors.append(f"{Path(path).name}: {e}")
            return None

    @staticmethod
    def _guess_season(stem: str, df: pd.DataFrame):
        """Dosya adından veya tarih sütunundan sezon tahmini."""
        import re
        m = re.search(r"(20\d{2})", stem)
        if m:
            return m.group(1)
        if "date" in df.columns and not df["date"].isna().all():
            year = df["date"].dropna().dt.year.mode()
            return str(year.iloc[0]) if not year.empty else "?"
        return "?"

    # ── Erişim ────────────────────────────────────────────────────────────────

    @property
    def df(self) -> Optional[pd.DataFrame]:
        return self._df

    def _all_teams(self) -> list[str]:
        if self._df is None:
            return []
        home = set(self._df["home_team"].unique())
        away = set(self._df["away_team"].unique())
        return list(home | away)

    def get_teams(self) -> list[str]:
        return sorted(self._all_teams())

    def is_loaded(self) -> bool:
        return self._df is not None and len(self._df) > 0

    def get_summary(self) -> str:
        if not self.is_loaded():
            return "Veri yüklenmedi."
        d = self._df
        return (
            f"Toplam maç: {len(d):,}\n"
            f"Takım sayısı: {len(self._all_teams())}\n"
            f"Tarih aralığı: {d['date'].min().date() if not d['date'].isna().all() else '?'} "
            f"– {d['date'].max().date() if not d['date'].isna().all() else '?'}\n"
            f"Ort. gol/maç: {d['total_goals'].mean():.2f}\n"
            f"Over 2.5 oranı: %{d['over25'].mean() * 100:.1f}"
        )
