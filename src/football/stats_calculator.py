"""
Stats Calculator – Takım bazlı istatistik hesapları.

Her takım için şunları hesaplar:
  • Ev/Deplasman ortalama gol (atılan / yenilen)
  • Over 2.5 oranı (ev / deplasman / genel)
  • Son N maç formu
  • Poisson için hücum/savunma güç katsayıları
"""

import math
from dataclasses import dataclass, field
from typing import Optional
import pandas as pd


@dataclass
class TeamStats:
    name: str

    # Ev maçları
    home_matches: int = 0
    home_goals_scored: float = 0.0
    home_goals_conceded: float = 0.0
    home_over25_rate: float = 0.0

    # Deplasman maçları
    away_matches: int = 0
    away_goals_scored: float = 0.0
    away_goals_conceded: float = 0.0
    away_over25_rate: float = 0.0

    # Genel
    total_matches: int = 0
    overall_over25_rate: float = 0.0

    # Poisson katsayıları (lig ortalamasına göre normalleştirilmiş)
    attack_home: float = 1.0
    attack_away: float = 1.0
    defense_home: float = 1.0
    defense_away: float = 1.0

    # Son form (son 5 maç Over 2.5 oranı)
    last5_over25_rate: float = 0.0
    last10_over25_rate: float = 0.0


class StatsCalculator:
    """
    DataFrame üzerinden takım istatistiklerini hesaplar.
    """

    def __init__(self, df: pd.DataFrame):
        self._df = df
        self._league_avg_home: float = 0.0
        self._league_avg_away: float = 0.0
        self._stats: dict[str, TeamStats] = {}
        self._calculate()

    # ── Hesaplama ─────────────────────────────────────────────────────────────

    def _calculate(self):
        df = self._df

        # Lig ortalamaları
        self._league_avg_home = df["home_goals"].mean()
        self._league_avg_away = df["away_goals"].mean()

        teams = set(df["home_team"].unique()) | set(df["away_team"].unique())

        for team in teams:
            s = TeamStats(name=team)

            home_df = df[df["home_team"] == team]
            away_df = df[df["away_team"] == team]

            # ── Ev ──────────────────────────────────────────────────────────
            if len(home_df) > 0:
                s.home_matches = len(home_df)
                s.home_goals_scored    = home_df["home_goals"].mean()
                s.home_goals_conceded  = home_df["away_goals"].mean()
                s.home_over25_rate     = home_df["over25"].mean()

            # ── Deplasman ───────────────────────────────────────────────────
            if len(away_df) > 0:
                s.away_matches = len(away_df)
                s.away_goals_scored    = away_df["away_goals"].mean()
                s.away_goals_conceded  = away_df["home_goals"].mean()
                s.away_over25_rate     = away_df["over25"].mean()

            # ── Genel ───────────────────────────────────────────────────────
            all_df = pd.concat([home_df, away_df]).sort_values("date")
            s.total_matches = len(all_df)
            s.overall_over25_rate = all_df["over25"].mean() if len(all_df) > 0 else 0.0

            # ── Son form ────────────────────────────────────────────────────
            if len(all_df) >= 5:
                s.last5_over25_rate  = all_df.tail(5)["over25"].mean()
            if len(all_df) >= 10:
                s.last10_over25_rate = all_df.tail(10)["over25"].mean()

            # ── Poisson katsayıları ─────────────────────────────────────────
            if self._league_avg_home > 0 and s.home_matches > 0:
                s.attack_home  = s.home_goals_scored   / self._league_avg_home
                s.defense_home = s.home_goals_conceded / self._league_avg_away
            if self._league_avg_away > 0 and s.away_matches > 0:
                s.attack_away  = s.away_goals_scored   / self._league_avg_away
                s.defense_away = s.away_goals_conceded / self._league_avg_home

            self._stats[team] = s

    # ── Erişim ────────────────────────────────────────────────────────────────

    def get(self, team: str) -> Optional[TeamStats]:
        return self._stats.get(team)

    def get_all_teams(self) -> list[str]:
        return sorted(self._stats.keys())

    def get_teams_by_league(self) -> list[tuple[str, str]]:
        """
        Her takım için birincil ligini döndürür.
        Returns: [(league, team), ...] — ligine göre sıralı.
        """
        home = self._df[["home_team", "league"]].rename(columns={"home_team": "team"})
        away = self._df[["away_team", "league"]].rename(columns={"away_team": "team"})
        combined = pd.concat([home, away], ignore_index=True)
        combined["league"] = combined["league"].fillna("Diğer").replace("", "Diğer")
        # Her takımın en çok oynandığı lig = birincil lig
        primary = (
            combined.groupby("team")["league"]
            .agg(lambda x: x.mode().iloc[0])
            .reset_index()
        )
        pairs = [(row["league"], row["team"]) for _, row in primary.iterrows()]
        return sorted(pairs, key=lambda x: (x[0].lower(), x[1].lower()))

    @property
    def league_avg_home(self) -> float:
        return self._league_avg_home

    @property
    def league_avg_away(self) -> float:
        return self._league_avg_away

    def team_summary(self, team: str) -> str:
        """İnsan okunabilir istatistik özeti."""
        s = self.get(team)
        if not s:
            return f"'{team}' için veri bulunamadı."

        lines = [
            f"{'─'*40}",
            f"  {team.upper()}",
            f"{'─'*40}",
            f"  Toplam maç   : {s.total_matches}",
            f"  Over 2.5     : %{s.overall_over25_rate*100:.1f}",
            f"  Son 5 maç    : %{s.last5_over25_rate*100:.1f}",
            f"  Son 10 maç   : %{s.last10_over25_rate*100:.1f}",
            "",
            f"  [Ev]",
            f"    Maç sayısı  : {s.home_matches}",
            f"    Ort. atılan : {s.home_goals_scored:.2f}",
            f"    Ort. yenilen: {s.home_goals_conceded:.2f}",
            f"    Over 2.5    : %{s.home_over25_rate*100:.1f}",
            "",
            f"  [Deplasman]",
            f"    Maç sayısı  : {s.away_matches}",
            f"    Ort. atılan : {s.away_goals_scored:.2f}",
            f"    Ort. yenilen: {s.away_goals_conceded:.2f}",
            f"    Over 2.5    : %{s.away_over25_rate*100:.1f}",
        ]
        return "\n".join(lines)

    def head_to_head(self, team_a: str, team_b: str) -> dict:
        """
        İki takım arasındaki geçmiş maçları analiz eder.
        team_a = "ev sahibi" perspektifi.
        """
        df = self._df
        # team_a ev sahibi
        a_home = df[(df["home_team"] == team_a) & (df["away_team"] == team_b)]
        # team_b ev sahibi
        b_home = df[(df["home_team"] == team_b) & (df["away_team"] == team_a)]

        total = len(a_home) + len(b_home)

        def _results(matches, home_col, away_col):
            wins   = (matches[home_col] > matches[away_col]).sum()
            draws  = (matches[home_col] == matches[away_col]).sum()
            losses = (matches[home_col] < matches[away_col]).sum()
            over25 = matches["over25"].sum()
            avg_g  = matches["total_goals"].mean() if len(matches) > 0 else 0.0
            return {
                "matches": len(matches),
                "wins":    int(wins),
                "draws":   int(draws),
                "losses":  int(losses),
                "over25":  int(over25),
                "avg_goals": round(float(avg_g), 2),
            }

        a_stats = _results(a_home, "home_goals", "away_goals")
        b_stats = _results(b_home, "home_goals", "away_goals")

        # Tüm karşılaşmalar (tarih sıralı, en yeniden eskiye)
        all_h2h = pd.concat([a_home, b_home]).sort_values("date", ascending=False)
        all_matches = []
        for _, row in all_h2h.iterrows():
            h, a = row["home_team"], row["away_team"]
            hg, ag = int(row["home_goals"]), int(row["away_goals"])
            result = "B" if hg == ag else ("H" if hg > ag else "D")
            dt = row["date"]
            date_str = str(dt)[:10] if not pd.isna(dt) else "?"
            all_matches.append({
                "home": h, "away": a,
                "score": f"{hg}-{ag}",
                "result": result,
                "over25": bool(row["over25"]),
                "date": date_str,
            })
        last5 = all_matches[:5]

        return {
            "total_matches": total,
            "team_a": team_a,
            "team_b": team_b,
            "a_as_home": a_stats,
            "b_as_home": b_stats,
            "last5": last5,
            "all_matches": all_matches,
        }

    def h2h_summary(self, team_a: str, team_b: str) -> str:
        """H2H istatistiklerini okunabilir metne çevirir."""
        h = self.head_to_head(team_a, team_b)
        if h["total_matches"] == 0:
            return f"'{team_a}' ile '{team_b}' arasında kayıtlı karşılaşma yok."

        a  = h["a_as_home"]
        b  = h["b_as_home"]
        lines = [
            f"{'═'*46}",
            f"  H2H: {team_a}  vs  {team_b}",
            f"  Toplam karşılaşma: {h['total_matches']}",
            f"{'─'*46}",
            f"  {team_a} EVİNDE ({a['matches']} maç):",
            f"    {team_a} kazandı : {a['wins']}",
            f"    Berabere         : {a['draws']}",
            f"    {team_b} kazandı : {a['losses']}",
            f"    Over 2.5         : {a['over25']}/{a['matches']}",
            f"    Ort. gol         : {a['avg_goals']}",
            f"{'─'*46}",
            f"  {team_b} EVİNDE ({b['matches']} maç):",
            f"    {team_b} kazandı : {b['wins']}",
            f"    Berabere         : {b['draws']}",
            f"    {team_a} kazandı : {b['losses']}",
            f"    Over 2.5         : {b['over25']}/{b['matches']}",
            f"    Ort. gol         : {b['avg_goals']}",
        ]
        if h["last5"]:
            lines.append(f"{'─'*46}")
            lines.append("  SON 5 KARŞILAŞMA:")
            for m in reversed(h["last5"]):
                icon = "⚽" if m["over25"] else "🔒"
                lines.append(
                    f"    {m['date']}  {m['home'][:14]:<14} {m['score']}  {m['away'][:14]}  {icon}"
                )
        lines.append(f"{'═'*46}")
        return "\n".join(lines)
