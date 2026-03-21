"""
Dixon-Coles Model - Model 2 prediction engine.

Algorithm:
  • Per-league attack / defense ratings fitted via time-weighted MLE
  • Dixon-Coles tau correction for low-scoring match correlation
  • Exponential time decay: more recent matches get more weight
  • H2H blending: when enough head-to-head history exists,
    OU and 1X2 probabilities are blended with H2H rates
  • Fallback to league averages for unknown teams
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from collections import defaultdict
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import gammaln
from scipy.stats import poisson

# ── Constants ─────────────────────────────────────────────────────────────────
XI      = 0.0018   # time-decay: half-life ≈ 385 days
MIN_MATCHES = 5    # min matches to fit a team's own rating
H2H_MIN = 3        # min H2H matches to blend


# ── Dixon-Coles tau correction ────────────────────────────────────────────────

def _tau(x: int, y: int, lam: float, mu: float, rho: float) -> float:
    if   x == 0 and y == 0: return max(1e-9, 1 - lam * mu * rho)
    elif x == 0 and y == 1: return max(1e-9, 1 + lam * rho)
    elif x == 1 and y == 0: return max(1e-9, 1 + mu  * rho)
    elif x == 1 and y == 1: return max(1e-9, 1 - rho)
    return 1.0


# ── Score probability matrix ──────────────────────────────────────────────────

def _score_matrix(lam: float, mu: float, rho: float, max_g: int = 9) -> np.ndarray:
    mat = np.zeros((max_g + 1, max_g + 1))
    for i in range(max_g + 1):
        pi = poisson.pmf(i, lam)
        for j in range(max_g + 1):
            pj = poisson.pmf(j, mu)
            mat[i, j] = pi * pj * _tau(i, j, lam, mu, rho)
    total = mat.sum()
    return mat / total if total > 0 else mat


def _probs_from_matrix(mat: np.ndarray) -> tuple[float, float, float, float]:
    """Return (p_home, p_draw, p_away, p_over25)."""
    p_home  = float(np.tril(mat, -1).sum())
    p_draw  = float(np.trace(mat))
    p_away  = float(np.triu(mat, 1).sum())
    n = mat.shape[0]
    p_over  = float(sum(mat[i, j] for i in range(n) for j in range(n) if i + j > 2))
    return p_home, p_draw, p_away, p_over


# ── League-level fitter ───────────────────────────────────────────────────────

class _LeagueFitter:
    """Fits Dixon-Coles parameters for one league."""

    def __init__(self, df: pd.DataFrame):
        self.teams: list[str] = []
        self.attack: dict[str, float]  = {}
        self.defense: dict[str, float] = {}
        self.home_adv: float = 1.3
        self.rho: float      = 0.0
        self._df = df
        self._fit(df)

    def _fit(self, df: pd.DataFrame):
        df = df.dropna(subset=["HomeTeam", "AwayTeam", "FTHG", "FTAG"]).copy()
        if len(df) < 10:
            self._fallback(df)
            return

        teams = sorted(set(df["HomeTeam"]) | set(df["AwayTeam"]))
        self.teams = teams
        n = len(teams)
        if n < 4:
            self._fallback(df)
            return

        idx = {t: i for i, t in enumerate(teams)}

        # Time weights
        max_date = df["Date"].max()
        days = (max_date - df["Date"]).dt.days.fillna(365).values.astype(float)
        weights = np.exp(-XI * days)

        ht = df["HomeTeam"].map(idx).values.astype(int)
        at = df["AwayTeam"].map(idx).values.astype(int)
        hg = df["FTHG"].values.astype(int)
        ag = df["FTAG"].values.astype(int)

        # Precompute log-gamma for goal values (vectorized DC)
        lg_hg = gammaln(hg + 1)
        lg_ag = gammaln(ag + 1)

        # Boolean masks for low-score DC correction
        m00 = (hg == 0) & (ag == 0)
        m01 = (hg == 0) & (ag == 1)
        m10 = (hg == 1) & (ag == 0)
        m11 = (hg == 1) & (ag == 1)

        def neg_ll(params: np.ndarray) -> float:
            log_att = params[:n]
            log_def = params[n:2*n]
            log_ha  = params[2*n]
            rho_    = params[2*n + 1]

            lam = np.exp(log_att[ht] + log_def[at] + log_ha)
            mu  = np.exp(log_att[at] + log_def[ht])
            lam = np.maximum(lam, 1e-9)
            mu  = np.maximum(mu,  1e-9)

            # Poisson log-likelihood (vectorized)
            ll = hg * np.log(lam) - lam - lg_hg + ag * np.log(mu) - mu - lg_ag

            # Dixon-Coles tau correction
            tau = np.ones(len(hg))
            tau[m00] = np.maximum(1e-9, 1 - lam[m00] * mu[m00] * rho_)
            tau[m01] = np.maximum(1e-9, 1 + lam[m01] * rho_)
            tau[m10] = np.maximum(1e-9, 1 + mu[m10]  * rho_)
            tau[m11] = np.maximum(1e-9, 1 - rho_)
            ll += np.log(tau)

            return -float(np.dot(weights, ll))

        x0 = np.zeros(2 * n + 2)
        x0[2 * n]     = math.log(1.25)
        x0[2 * n + 1] = -0.05
        constraints   = [{"type": "eq", "fun": lambda p, n=n: p[:n].sum()}]
        bounds        = [(None, None)] * (2*n) + [(None, None), (-0.5, 0.5)]

        try:
            res = minimize(neg_ll, x0, method="SLSQP",
                           bounds=bounds, constraints=constraints,
                           options={"maxiter": 300, "ftol": 1e-7})
            params = res.x
            for team, i in idx.items():
                self.attack[team]  = math.exp(params[i])
                self.defense[team] = math.exp(params[n + i])
            self.home_adv = math.exp(params[2*n])
            self.rho      = float(params[2*n + 1])
        except Exception:
            self._fallback(df)

    def _fallback(self, df: pd.DataFrame):
        """Simple rate-based fallback."""
        if df.empty:
            return
        avg_h = df["FTHG"].mean() or 1.3
        avg_a = df["FTAG"].mean() or 1.0
        self.home_adv = avg_h / avg_a if avg_a > 0 else 1.3
        self.rho = -0.05

        all_teams = sorted(set(df["HomeTeam"]) | set(df["AwayTeam"]))
        self.teams = all_teams
        for t in all_teams:
            hm = df[df["HomeTeam"] == t]["FTHG"]
            aw = df[df["AwayTeam"] == t]["FTAG"]
            scored   = pd.concat([hm, aw]).mean() or avg_h
            home_def = df[df["HomeTeam"] == t]["FTAG"]
            away_def = df[df["AwayTeam"] == t]["FTHG"]
            conceded = pd.concat([home_def, away_def]).mean() or avg_a
            self.attack[t]  = scored   / ((avg_h + avg_a) / 2)
            self.defense[t] = conceded / ((avg_h + avg_a) / 2)

    def lambdas(self, home: str, away: str) -> tuple[float, float]:
        avg_att = np.mean(list(self.attack.values())) if self.attack else 1.0
        avg_def = np.mean(list(self.defense.values())) if self.defense else 1.0
        h_att = self.attack.get(home, avg_att)
        h_def = self.defense.get(home, avg_def)
        a_att = self.attack.get(away, avg_att)
        a_def = self.defense.get(away, avg_def)
        lam = h_att * a_def * self.home_adv
        mu  = a_att * h_def
        return max(lam, 0.1), max(mu, 0.1)


# ── Main DCModel class ────────────────────────────────────────────────────────

class DCModel:
    """
    Dixon-Coles model fitted per league.
    Thread-safe after `fit()` completes.
    """

    def __init__(self):
        self._df: pd.DataFrame          = pd.DataFrame()
        self._fitters: dict[str, _LeagueFitter] = {}
        self._team_league: dict[str, str]       = {}
        self.ready: bool = False
        self.n_matches: int = 0
        self.n_teams:   int = 0
        self.leagues:   list[str] = []

    # ── Cache helpers ─────────────────────────────────────────────────────────

    @staticmethod
    def cache_key(csv_paths: list[str]) -> str:
        """Hash of sorted paths + modification times. v2_2020: 2020 öncesi filtrelendi."""
        parts = ["v2_2020"]
        for p in sorted(csv_paths):
            try:
                parts.append(f"{p}|{Path(p).stat().st_mtime:.0f}")
            except OSError:
                parts.append(p)
        return hashlib.md5("\n".join(parts).encode()).hexdigest()

    def save_cache(self, cache_file: str, csv_paths: list[str]):
        """Serialize fitted parameters to JSON."""
        if not self.ready:
            return
        data = {
            "cache_key":   self.cache_key(csv_paths),
            "csv_paths":   list(csv_paths),
            "n_matches":   self.n_matches,
            "n_teams":     self.n_teams,
            "leagues":     self.leagues,
            "team_league": self._team_league,
            "fitters": {
                lg: {
                    "attack":   f.attack,
                    "defense":  f.defense,
                    "home_adv": f.home_adv,
                    "rho":      f.rho,
                }
                for lg, f in self._fitters.items()
            },
        }
        try:
            Path(cache_file).parent.mkdir(parents=True, exist_ok=True)
            with open(cache_file, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False)
        except Exception:
            pass

    def load_cache(self, cache_file: str, csv_paths: list[str]) -> bool:
        """Load from cache if key matches. Returns True on success."""
        try:
            if not Path(cache_file).exists():
                return False
            with open(cache_file, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if data.get("cache_key") != self.cache_key(csv_paths):
                return False

            self._team_league = data["team_league"]
            self.leagues      = data["leagues"]
            self.n_matches    = data["n_matches"]
            self.n_teams      = data["n_teams"]

            self._fitters = {}
            for lg, fd in data["fitters"].items():
                f = _LeagueFitter.__new__(_LeagueFitter)
                f.teams    = list(fd["attack"].keys())
                f.attack   = fd["attack"]
                f.defense  = fd["defense"]
                f.home_adv = fd["home_adv"]
                f.rho      = fd["rho"]
                self._fitters[lg] = f

            self.ready = True
            return True
        except Exception:
            return False

    # ── Data loading & fitting ────────────────────────────────────────────────

    def fit(self, df: pd.DataFrame):
        """Fit the model on the supplied DataFrame (blocking, run in thread)."""
        self._df = df.copy()
        self._fitters = {}
        self._team_league = {}

        leagues = df["league"].dropna().unique()
        self.leagues = sorted(leagues.tolist())

        for league in leagues:
            sub = df[df["league"] == league].copy()
            self._fitters[league] = _LeagueFitter(sub)

        # Build team → primary league map via vectorized groupby
        home_lg = df[["HomeTeam", "league"]].rename(columns={"HomeTeam": "team"})
        away_lg = df[["AwayTeam", "league"]].rename(columns={"AwayTeam": "team"})
        all_lg  = pd.concat([home_lg, away_lg], ignore_index=True)
        counts  = all_lg.groupby(["team", "league"]).size().reset_index(name="n")
        primary = counts.loc[counts.groupby("team")["n"].idxmax()]
        self._team_league = dict(zip(primary["team"], primary["league"]))

        self.ready      = True
        self.n_matches  = len(df)
        self.n_teams    = len(self._team_league)

    # ── Prediction ────────────────────────────────────────────────────────────

    def _get_fitter(self, team_a: str, team_b: str) -> _LeagueFitter | None:
        lg_a = self._team_league.get(team_a)
        lg_b = self._team_league.get(team_b)
        if lg_a and lg_a in self._fitters:
            return self._fitters[lg_a]
        if lg_b and lg_b in self._fitters:
            return self._fitters[lg_b]
        return None

    def predict(self, home: str, away: str) -> dict:
        """Return full prediction dict."""
        fitter = self._get_fitter(home, away)

        if fitter is None:
            return {"error": "Takım verisi yok"}

        lam, mu = fitter.lambdas(home, away)
        rho      = fitter.rho

        # ── H2H blending ─────────────────────────────────────────────────────
        h2h      = self._h2h(home, away)
        h2h_total = h2h.get("total", 0)
        ou_h2h_note = ""
        h2h_note    = ""

        if h2h_total >= H2H_MIN:
            h2h_avg   = h2h["avg_goals"]
            h2h_over  = h2h["over25"] / h2h_total
            model_avg = lam + mu
            # Blend expected goals
            blended_avg = 0.45 * model_avg + 0.55 * h2h_avg
            if model_avg > 0:
                scale = blended_avg / model_avg
                lam = max(lam * scale, 0.1)
                mu  = max(mu  * scale, 0.1)
            ou_h2h_note = (f"H2H: {h2h_total} maç — "
                           f"Over {h2h['over25']}/{h2h_total} "
                           f"(ort. {h2h_avg:.2f} gol/maç)")
        else:
            ou_h2h_note = f"H2H veri yok veya yetersiz ({h2h_total} maç)"

        # ── Dixon-Coles score matrix & base probs ─────────────────────────────
        mat = _score_matrix(lam, mu, rho)
        p_home, p_draw, p_away, p_over = _probs_from_matrix(mat)
        p_under = 1 - p_over

        # ── 1X2 H2H blending ─────────────────────────────────────────────────
        a_home = h2h.get("a_as_home", 0)
        if a_home >= H2H_MIN:
            h2h_hw  = h2h["a_wins_home"] / a_home
            h2h_dr  = h2h["a_draw_home"] / a_home
            h2h_aw  = h2h["a_loss_home"] / a_home
            w = 0.5
            p_home  = w * p_home + (1 - w) * h2h_hw
            p_draw  = w * p_draw + (1 - w) * h2h_dr
            p_away  = w * p_away + (1 - w) * h2h_aw
            total   = p_home + p_draw + p_away
            if total > 0:
                p_home /= total
                p_draw /= total
                p_away /= total
            h2h_note = (f"H2H (ev: {home}): "
                        f"{h2h['a_wins_home']}G/{h2h['a_draw_home']}B/{h2h['a_loss_home']}M "
                        f"({a_home} maç)")
        else:
            b_home = h2h.get("b_as_home", 0)
            h2h_note = (f"H2H veri yetersiz ({h2h_total} maç)" if h2h_total < H2H_MIN
                        else f"H2H: {b_home} ev maçı yeterli değil")

        # ── Confidence ────────────────────────────────────────────────────────
        ou_diff  = abs(p_over - p_under)
        max_1x2  = max(p_home, p_draw, p_away)

        ou_conf   = "Yüksek" if ou_diff >= 0.22 else ("Orta" if ou_diff >= 0.09 else "Düşük")
        res_conf  = "Yüksek" if max_1x2  >= 0.52 else ("Orta" if max_1x2  >= 0.40 else "Düşük")

        if h2h_total < H2H_MIN:
            ou_conf  = "Orta" if ou_conf  == "Yüksek" else ou_conf
            res_conf = "Orta" if res_conf == "Yüksek" else res_conf

        # ── Verdicts ─────────────────────────────────────────────────────────
        ou_verdict  = "OVER 2.5" if p_over >= 0.5 else "UNDER 2.5"
        if   p_home >= p_draw and p_home >= p_away: res_verdict = "EV SAHİBİ KAZANIR"
        elif p_draw >= p_home and p_draw >= p_away: res_verdict = "BERABERE"
        else:                                        res_verdict = "DEPLASMAN KAZANIR"

        return {
            "expected_home":     lam,
            "expected_away":     mu,
            "expected_total":    lam + mu,
            "prob_over":         p_over,
            "prob_under":        p_under,
            "prob_home_win":     p_home,
            "prob_draw":         p_draw,
            "prob_away_win":     p_away,
            "ou_verdict":        ou_verdict,
            "ou_confidence":     ou_conf,
            "result_verdict":    res_verdict,
            "result_confidence": res_conf,
            "ou_h2h_note":       ou_h2h_note,
            "h2h_note":          h2h_note,
            "model":             "Dixon-Coles",
        }

    # ── H2H statistics ────────────────────────────────────────────────────────

    def _h2h(self, team_a: str, team_b: str) -> dict:
        df = self._df
        if df.empty:
            return {"total": 0}
        mask = (
            ((df["HomeTeam"] == team_a) & (df["AwayTeam"] == team_b)) |
            ((df["HomeTeam"] == team_b) & (df["AwayTeam"] == team_a))
        )
        sub = df[mask]
        total = len(sub)
        if total == 0:
            return {"total": 0}
        over25    = int((sub["total_goals"] > 2.5).sum())
        avg_goals = float(sub["total_goals"].mean())

        a_home       = sub[sub["HomeTeam"] == team_a]
        a_wins_home  = int((a_home["FTR"] == "H").sum())
        a_draw_home  = int((a_home["FTR"] == "D").sum())
        a_loss_home  = int((a_home["FTR"] == "A").sum())

        b_home       = sub[sub["HomeTeam"] == team_b]
        b_wins_home  = int((b_home["FTR"] == "H").sum())
        b_draw_home  = int((b_home["FTR"] == "D").sum())
        b_loss_home  = int((b_home["FTR"] == "A").sum())

        return {
            "total":        total,
            "over25":       over25,
            "avg_goals":    avg_goals,
            "a_as_home":    len(a_home),
            "a_wins_home":  a_wins_home,
            "a_draw_home":  a_draw_home,
            "a_loss_home":  a_loss_home,
            "b_as_home":    len(b_home),
            "b_wins_home":  b_wins_home,
            "b_draw_home":  b_draw_home,
            "b_loss_home":  b_loss_home,
        }

    def get_h2h_matches_list(self, team_a: str, team_b: str) -> list[dict]:
        """Tarihleriyle birlikte tüm H2H maçlarını döndürür."""
        df = self._df
        if df.empty:
            return []
        mask = (
            ((df["HomeTeam"] == team_a) & (df["AwayTeam"] == team_b)) |
            ((df["HomeTeam"] == team_b) & (df["AwayTeam"] == team_a))
        )
        sub = df[mask].sort_values("Date", ascending=False)
        out = []
        for _, row in sub.iterrows():
            h, a = row["HomeTeam"], row["AwayTeam"]
            hg, ag = int(row["FTHG"]), int(row["FTAG"])
            dt = row["Date"]
            date_str = str(dt)[:10] if not pd.isna(dt) else "?"
            out.append({"home": h, "away": a, "score": f"{hg}-{ag}", "date": date_str})
        return out

    # ── Helpers ───────────────────────────────────────────────────────────────

    def get_teams_by_league(self) -> list[tuple[str, str]]:
        return sorted(
            (lg, t) for t, lg in self._team_league.items()
        )

    def known_teams(self) -> set[str]:
        return set(self._team_league.keys())
