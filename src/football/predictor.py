"""
Predictor – Poisson tabanlı Over/Under 2.5 tahmin motoru.

Poisson dağılımı:
  P(k gol) = (λ^k × e^-λ) / k!

  λ_home = attack_home × defense_away × league_avg_home
  λ_away = attack_away × defense_home × league_avg_away

  P(over 2.5) = 1 - P(toplam ≤ 2)
              = 1 - Σ P(h=i, a=j) for i+j ≤ 2
"""

import math
from dataclasses import dataclass
from typing import Optional
from .stats_calculator import StatsCalculator, TeamStats


@dataclass
class ResultPrediction:
    home_team: str
    away_team: str
    prob_home_win: float
    prob_draw: float
    prob_away_win: float
    verdict: str        # "EV SAHİBİ KAZANIR" / "BERABERE" / "DEPLASMAN KAZANIR"
    confidence: str
    h2h_note: str = ""  # H2H verisi kullanıldıysa açıklama

    def summary_line(self) -> str:
        icon = {"EV SAHİBİ KAZANIR": "🏠", "BERABERE": "🟰", "DEPLASMAN KAZANIR": "✈️"}.get(self.verdict, "")
        note = f"  ({self.h2h_note})" if self.h2h_note else ""
        return (
            f"  {icon} {self.verdict:<22} "
            f"[Ev %{self.prob_home_win*100:.1f} | Ber %{self.prob_draw*100:.1f} | Dep %{self.prob_away_win*100:.1f}]"
            f"  [{self.confidence}]{note}"
        )


@dataclass
class PredictionResult:
    home_team: str
    away_team: str

    # Beklenen goller
    expected_home: float
    expected_away: float
    expected_total: float

    # Tahmin
    prob_over25: float      # 0-1 arası
    prob_under25: float
    verdict: str            # "OVER 2.5" veya "UNDER 2.5"
    confidence: str         # "Düşük / Orta / Yüksek"

    # Ek bilgi
    home_over25_rate: float
    away_over25_rate: float
    home_last5: float
    away_last5: float

    # Puan skoru (0-100)
    score: float

    # H2H notu (Over/Under için)
    ou_h2h_note: str = ""

    # Sonuç tahmini (1X2)
    result_pred: "ResultPrediction | None" = None

    def summary(self) -> str:
        bar_o = "█" * int(self.prob_over25 * 20)
        bar_u = "█" * int(self.prob_under25 * 20)
        lines = [
            f"{'═'*44}",
            f"  {self.home_team}  vs  {self.away_team}",
            f"{'═'*44}",
            f"  Beklenen gol    : {self.home_team[:12]:<12} {self.expected_home:.2f}",
            f"                    {self.away_team[:12]:<12} {self.expected_away:.2f}",
            f"                    Toplam         {self.expected_total:.2f}",
            "",
            f"  OVER  2.5  %{self.prob_over25*100:5.1f}  {bar_o}",
            f"  UNDER 2.5  %{self.prob_under25*100:5.1f}  {bar_u}",
            "",
            f"  ► TAHMİN     : {self.verdict}",
            f"  ► Güven      : {self.confidence}",
            f"  ► Skor       : {self.score:.0f}/100",
            "",
            f"  Geçmiş Over 2.5 (genel):",
            f"    {self.home_team[:18]:<18} (ev)      %{self.home_over25_rate*100:.1f}",
            f"    {self.away_team[:18]:<18} (dep.)    %{self.away_over25_rate*100:.1f}",
            f"    Son 5: ev %{self.home_last5*100:.0f}  |  dep. %{self.away_last5*100:.0f}",
            f"  ℹ  {self.ou_h2h_note}" if self.ou_h2h_note else "",
        ]
        lines = [l for l in lines if l != ""]   # boş satırları temizle
        if self.result_pred:
            lines += [
                "",
                f"  MAÇ SONUCU TAHMİNİ (1X2):",
                self.result_pred.summary_line(),
            ]
        lines.append(f"{'─'*44}")
        return "\n".join(lines)


def _poisson_prob(lam: float, k: int) -> float:
    """P(X = k) Poisson."""
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return (lam ** k) * math.exp(-lam) / math.factorial(k)


def _prob_total_le(lam_h: float, lam_a: float, max_total: int) -> float:
    """P(home + away <= max_total) bağımsız Poisson."""
    prob = 0.0
    for h in range(max_total + 1):
        for a in range(max_total + 1 - h):
            prob += _poisson_prob(lam_h, h) * _poisson_prob(lam_a, a)
    return prob


def _prob_1x2(lam_h: float, lam_a: float, max_goals: int = 10) -> tuple[float, float, float]:
    """
    Poisson ile 1X2 olasılıkları.
    Returns: (P_home_win, P_draw, P_away_win)
    """
    p_home = p_draw = p_away = 0.0
    for h in range(max_goals + 1):
        ph = _poisson_prob(lam_h, h)
        for a in range(max_goals + 1):
            pa = _poisson_prob(lam_a, a)
            p  = ph * pa
            if h > a:
                p_home += p
            elif h == a:
                p_draw += p
            else:
                p_away += p
    total = p_home + p_draw + p_away
    if total > 0:
        p_home /= total
        p_draw  /= total
        p_away  /= total
    return p_home, p_draw, p_away


class Predictor:
    """Poisson tabanlı O/U 2.5 tahmin motoru."""

    def __init__(self, stats: StatsCalculator):
        self._stats = stats

    def predict(self, home_team: str, away_team: str) -> Optional[PredictionResult]:
        """
        İki takım arasındaki maç için O/U 2.5 tahmini üretir.
        """
        hs: TeamStats = self._stats.get(home_team)
        as_: TeamStats = self._stats.get(away_team)

        if not hs or not as_:
            return None

        lam_home = (hs.attack_home * as_.defense_away * self._stats.league_avg_home)
        lam_away = (as_.attack_away * hs.defense_home * self._stats.league_avg_away)

        # Sıfır koruması
        lam_home = max(lam_home, 0.1)
        lam_away = max(lam_away, 0.1)

        # ── H2H verisiyle lambda ayarlaması ──────────────────────────────────
        # İki takım arasındaki TÜM karşılaşmalardaki gol ortalamasını kullan
        h2h       = self._stats.head_to_head(home_team, away_team)
        a_home    = h2h["a_as_home"]
        b_home    = h2h["b_as_home"]
        h2h_total = h2h["total_matches"]

        ou_h2h_note = ""
        lam_home_final = lam_home
        lam_away_final = lam_away

        if h2h_total >= 2:
            h2h_over25_count = a_home["over25"] + b_home["over25"]
            h2h_over25_rate  = h2h_over25_count / h2h_total

            # H2H ortalama toplam gol
            h2h_avg_goals = (
                a_home["avg_goals"] * a_home["matches"] +
                b_home["avg_goals"] * b_home["matches"]
            ) / h2h_total

            # H2H ağırlığı: her maç %12, max %60
            # (4 maç → %48, 5+ maç → %60)
            w_h2h = min(0.60, h2h_total * 0.12)

            # Lambda'ları H2H ortalamasına doğru kaydır
            # Böylece Poisson hesabı da H2H'ı yansıtır
            total_poi = lam_home + lam_away
            blended_total = (1 - w_h2h) * total_poi + w_h2h * h2h_avg_goals
            scale = blended_total / total_poi if total_poi > 0 else 1.0
            lam_home_final = max(lam_home * scale, 0.1)
            lam_away_final = max(lam_away * scale, 0.1)

            # Poisson'u ayarlı lambda ile hesapla
            prob_under_adj = _prob_total_le(lam_home_final, lam_away_final, 2)
            prob_over_adj  = 1.0 - prob_under_adj

            # Tarihsel oran: H2H direct rate (genel değil)
            hist_over = h2h_over25_rate

            # Hibrit: %70 ayarlı-Poisson + %30 H2H direct rate
            hybrid = 0.70 * prob_over_adj + 0.30 * hist_over

            ou_h2h_note = (
                f"H2H: {h2h_total} maç — Over {h2h_over25_count}/{h2h_total} "
                f"(ort. {h2h_avg_goals:.2f} gol/maç)  "
                f"→ Beklenen gol H2H ile ayarlandı: {blended_total:.2f}"
            )
        else:
            # H2H yok: tamamen genel istatistikler
            prob_under = _prob_total_le(lam_home, lam_away, 2)
            prob_over  = 1.0 - prob_under
            hist_over  = (hs.home_over25_rate + as_.away_over25_rate) / 2
            hybrid     = 0.70 * prob_over + 0.30 * hist_over
            ou_h2h_note = "H2H verisi yok — genel gol istatistiklerinden tahmin"

        verdict = "OVER 2.5" if hybrid >= 0.50 else "UNDER 2.5"

        delta = abs(hybrid - 0.50)
        if delta >= 0.15:
            confidence = "Yüksek"
        elif delta >= 0.08:
            confidence = "Orta"
        else:
            confidence = "Düşük"
        # H2H yoksa güveni bir basamak düşür
        if h2h_total == 0 and confidence == "Yüksek":
            confidence = "Orta"

        score = hybrid * 100

        # ── 1X2 tahmini ──────────────────────────────────────────────────────
        # H2H ile ayarlanmış lambda'larla Poisson
        ph, pd_, pa = _prob_1x2(lam_home_final, lam_away_final)

        # H2H ev verisiyle harmanlama
        # Sadece "home_team evde oynayıp away_team deplasmanına gittiği" maçları kullan
        # (h2h zaten yukarıda hesaplandı)
        a_home = h2h["a_as_home"]   # home_team'in EV SAHİBİ olduğu H2H maçlar
        h2h_n  = a_home["matches"]
        h2h_note = ""

        if h2h_n >= 2:
            # H2H ev kazanma oranları (sadece bu spesifik ev/deplasman konfigürasyonu)
            h2h_ph = a_home["wins"]   / h2h_n
            h2h_pd = a_home["draws"]  / h2h_n
            h2h_pa = a_home["losses"] / h2h_n

            # H2H ağırlığı: 2 maç→%20, 5 maç→%40, 10+ maç→%50 (max)
            w_h2h = min(0.50, h2h_n * 0.08)
            w_poi  = 1.0 - w_h2h

            ph  = w_poi * ph  + w_h2h * h2h_ph
            pd_ = w_poi * pd_ + w_h2h * h2h_pd
            pa  = w_poi * pa  + w_h2h * h2h_pa

            # Normalleştir (yuvarlama hatası için)
            _s = ph + pd_ + pa
            ph /= _s; pd_ /= _s; pa /= _s

            h2h_note = (
                f"H2H ev: {h2h_n} maç — "
                f"{a_home['wins']}G {a_home['draws']}B {a_home['losses']}M"
            )
        else:
            h2h_note = "H2H ev verisi yok — genel istatistiklerden tahmin"

        max_p = max(ph, pd_, pa)
        if max_p == ph:
            res_verdict = "EV SAHİBİ KAZANIR"
        elif max_p == pd_:
            res_verdict = "BERABERE"
        else:
            res_verdict = "DEPLASMAN KAZANIR"

        res_delta = max_p - (1 / 3)
        res_conf  = "Yüksek" if res_delta >= 0.20 else ("Orta" if res_delta >= 0.10 else "Düşük")
        # H2H yoksa güveni bir basamak düşür
        if h2h_n == 0 and res_conf == "Yüksek":
            res_conf = "Orta"

        result_pred = ResultPrediction(
            home_team=home_team,
            away_team=away_team,
            prob_home_win=ph,
            prob_draw=pd_,
            prob_away_win=pa,
            verdict=res_verdict,
            confidence=res_conf,
            h2h_note=h2h_note,
        )

        return PredictionResult(
            home_team=home_team,
            away_team=away_team,
            expected_home=lam_home_final,
            expected_away=lam_away_final,
            expected_total=lam_home_final + lam_away_final,
            prob_over25=hybrid,
            prob_under25=1.0 - hybrid,
            verdict=verdict,
            confidence=confidence,
            home_over25_rate=hs.home_over25_rate,
            away_over25_rate=as_.away_over25_rate,
            home_last5=hs.last5_over25_rate,
            away_last5=as_.last5_over25_rate,
            score=score,
            ou_h2h_note=ou_h2h_note,
            result_pred=result_pred,
        )

    def predict_batch(self, matches: list[tuple[str, str]]) -> list[dict]:
        """
        Birden fazla maç için toplu tahmin.
        matches: [(home, away), ...]
        """
        results = []
        for home, away in matches:
            r = self.predict(home, away)
            if r:
                results.append({
                    "home": home,
                    "away": away,
                    "verdict": r.verdict,
                    "prob_over": f"%{r.prob_over25*100:.1f}",
                    "prob_under": f"%{r.prob_under25*100:.1f}",
                    "expected": f"{r.expected_total:.2f}",
                    "confidence": r.confidence,
                    "score": f"{r.score:.0f}",
                    "result_verdict": r.result_pred.verdict    if r.result_pred else "",
                    "result_conf":    r.result_pred.confidence if r.result_pred else "",
                    "h2h_note":       r.result_pred.h2h_note   if r.result_pred else "",
                    "prob_home_win": f"%{r.result_pred.prob_home_win*100:.1f}" if r.result_pred else "",
                    "prob_draw":     f"%{r.result_pred.prob_draw*100:.1f}"     if r.result_pred else "",
                    "prob_away_win": f"%{r.result_pred.prob_away_win*100:.1f}" if r.result_pred else "",
                    "prediction_obj": r,
                })
        return results
