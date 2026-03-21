"""
Loader for football-data.org style CSVs (Model 2).

Supported column schemas:
  - Standard:  HomeTeam, AwayTeam, FTHG, FTAG, FTR, Date  (most leagues)
  - Alt:       Home, Away, HG, AG, Res, Date               (pko-bp-ekstraklasa etc.)
"""

from __future__ import annotations

import re
from pathlib import Path

import chardet
import pandas as pd

# ── Column aliases ────────────────────────────────────────────────────────────
_ALIAS: dict[str, str] = {
    "Home":     "HomeTeam",
    "Away":     "AwayTeam",
    "HG":       "FTHG",
    "AG":       "FTAG",
    "Res":      "FTR",
    "Result":   "FTR",
    "FullTimeResult": "FTR",
    "home_team": "HomeTeam",
    "away_team": "AwayTeam",
}

_REQUIRED = ["HomeTeam", "AwayTeam", "FTHG", "FTAG", "FTR", "Date"]


def _detect_enc(path: str, sample: int = 200_000) -> str:
    with open(path, "rb") as fh:
        raw = fh.read(sample)
    return chardet.detect(raw).get("encoding") or "utf-8"


def _parse_date(series: pd.Series) -> pd.Series:
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d.%m.%Y", "%m/%d/%Y"):
        try:
            parsed = pd.to_datetime(series, format=fmt, errors="raise")
            return parsed
        except Exception:
            pass
    return pd.to_datetime(series, dayfirst=True, errors="coerce")


def load_csv(path: str) -> tuple[pd.DataFrame, list[str]]:
    """Load one CSV. Returns (df, errors)."""
    errors: list[str] = []
    name = Path(path).stem
    enc = _detect_enc(path)

    df = pd.DataFrame()
    for e in [enc, "utf-8", "latin-1", "cp1252", "utf-8-sig"]:
        try:
            df = pd.read_csv(path, encoding=e, on_bad_lines="skip", low_memory=False)
            break
        except Exception as ex:
            errors.append(f"{name}: {ex}")

    if df.empty:
        return df, errors

    # Rename aliases
    df = df.rename(columns=_ALIAS)

    # Check required
    missing = [c for c in _REQUIRED if c not in df.columns]
    if missing:
        return pd.DataFrame(), [f"{name}: eksik sütunlar {missing}"]

    # Parse date
    date_parsed = _parse_date(df["Date"])

    # Goals numeric
    fthg = pd.to_numeric(df["FTHG"], errors="coerce")
    ftag = pd.to_numeric(df["FTAG"], errors="coerce")

    # FTR normalise
    ftr_map = {"1": "H", "X": "D", "2": "A",
               "h": "H", "d": "D", "a": "A"}
    ftr = df["FTR"].astype(str).str.strip().replace(ftr_map)

    # League label
    if "Div" in df.columns:
        league_col = df["Div"].fillna(name).astype(str)
    elif "League" in df.columns:
        league_col = df["League"].fillna(name).astype(str)
    else:
        league_col = pd.Series([name] * len(df), index=df.index)

    # Home / Away team names
    home_col = df["HomeTeam"].astype(str).str.strip()
    away_col = df["AwayTeam"].astype(str).str.strip()

    # Build clean dataframe with only needed columns
    clean = pd.DataFrame({
        "Date":       date_parsed,
        "HomeTeam":   home_col,
        "AwayTeam":   away_col,
        "FTHG":       fthg,
        "FTAG":       ftag,
        "FTR":        ftr,
        "league":     league_col,
    })

    # Drop bad rows
    clean = clean.dropna(subset=["Date", "FTHG", "FTAG"])
    clean = clean[clean["FTR"].isin(["H", "D", "A"])]
    # 2020 öncesi verileri kullanma
    cutoff = pd.Timestamp("2020-01-01")
    clean = clean[clean["Date"].notna() & (clean["Date"] >= cutoff)]
    clean["FTHG"] = clean["FTHG"].astype(int)
    clean["FTAG"] = clean["FTAG"].astype(int)
    clean["total_goals"] = clean["FTHG"] + clean["FTAG"]
    clean["over25"] = (clean["total_goals"] > 2.5).astype(int)

    return clean.reset_index(drop=True), []


def load_csvs(paths: list[str]) -> tuple[pd.DataFrame, list[str]]:
    """Load and combine multiple CSVs. 2020 öncesi veriler filtrelenir."""
    dfs, errs = [], []
    for p in paths:
        df, e = load_csv(p)
        errs.extend(e)
        if not df.empty:
            dfs.append(df)
    if not dfs:
        return pd.DataFrame(), errs
    combined = pd.concat(dfs, ignore_index=True).sort_values("Date").reset_index(drop=True)
    return combined, errs
