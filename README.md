# ⚽ Maç Tahmini

Futbol maç sonucu tahmin uygulaması. CSV verilerinden ve football-data.org API'sinden yararlanarak Over/Under 2.5 ve 1X2 (Ev/Berabere/Deplasman) tahminleri üretir.

[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

---

## Özellikler

- **Model 1** — Ağırlıklı Poisson + H2H (head-to-head) istatistikleri
- **Model 2** — Dixon-Coles modeli + H2H (lig bazında eğitim, önbellekleme)
- **Otomatik tahmin** — football-data.org API ile yaklaşan maçları çekip tahmin
- **Manuel tahmin** — CSV'deki takımlar için elle tahmin
- **Kaydedilen tahminler** — Sonuçları işaretleyip tutma oranını takip
- **EXE paketi** — PyInstaller ile tek dosya Windows uygulaması

---

## Kurulum

### Gereksinimler

- **Python 3.10+**
- [football-data.org](https://www.football-data.org/) ücretsiz API anahtarı

### Kurulum adımları

```bash
# 1. Depoyu klonlayın
git clone https://github.com/LeventDonmez/mac-tahmini.git
cd mac-tahmini

# 2. Sanal ortam oluşturun
python -m venv .venv

# 3. Etkinleştirin
# Windows:
.venv\Scripts\activate
# Mac/Linux:
source .venv/bin/activate

# 4. Bağımlılıkları yükleyin
pip install -r requirements.txt

# 5. Çalıştırın
python app.py
```

---

## CSV Formatları

### Model 1 (full_data.csv benzeri)

Gerekli sütunlar: `League`, `Home`, `Away`, `Date`, gol sütunları (`H_Score`, `A_Score` veya benzeri).

### Model 2 (football-data.org)

Standart sütunlar: `Div`, `Date`, `HomeTeam`, `AwayTeam`, `FTHG`, `FTAG`, `FTR`.

Örnek ligler: Premier League, La Liga, Bundesliga, Serie A, Super Lig, vb.

---

## EXE Oluşturma

```bash
pip install pyinstaller
pyinstaller mac_tahmini.spec --noconfirm
```

Çıktı: `dist/MacTahmini/MacTahmini.exe`

---

## Kullanım

1. **Veri Yükle** — Model 1 için CSV yükleyin (sürükle-bırak veya dosya seçici)
2. **Model 2** — Dixon-Coles için football-data.org formatında CSV'leri yükleyin
3. **Otomatik** — API anahtarını girin, yaklaşan maçları çekin, her iki model tahmin üretir
4. **Manuel** — Takım seçip tahmin alın, H2H istatistiklerini görün
5. **Kaydedilenler** — Tahminleri kaydedin, sonuçları işaretleyin

Veriler `%APPDATA%\MacTahmini\` altında saklanır (EXE modunda).

---

## Lisans

MIT License — [LICENSE](LICENSE) dosyasına bakın.
