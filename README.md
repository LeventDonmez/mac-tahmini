# ⚽ Match Prediction

A football match prediction desktop app that uses CSV datasets and the [football-data.org](https://www.football-data.org/) API to generate Over/Under 2.5 and 1X2 predictions.

[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

---

## Features

- **Model 1** — Weighted Poisson model with head-to-head statistics
- **Model 2** — Dixon-Coles model with league-based training and caching
- **Automatic predictions** — Fetch upcoming matches from `football-data.org`
- **Manual predictions** — Select teams directly from loaded CSV data
- **Saved predictions** — Track whether predictions were correct
- **Head-to-head popup** — View historical match results with dates
- **Windows EXE build** — Package the app with PyInstaller

---

## Requirements

- **Python 3.10+**
- A free [football-data.org API key](https://www.football-data.org/client/register)

---

## Installation

```bash
# 1. Clone the repository
git clone https://github.com/LeventDonmez/Match_Prediction.git
cd Match_Prediction

# 2. Create a virtual environment
python -m venv .venv

# 3. Activate it
# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate

# 4. Install dependencies
pip install -r requirements.txt

# 5. Run the app
python app.py
```

---

## Included Football Datasets

The repository includes sample football datasets under `Datas/`:

- `Datas/Model_1/full_data.csv` for the weighted Poisson workflow
- `Datas/Model_2/` for Dixon-Coles league datasets

Included Model 2 leagues:

- Premier League
- Championship
- League One
- League Two
- Bundesliga
- 2. Bundesliga
- La Liga
- La Liga 2
- Ligue 1
- Ligue 2
- Serie A
- Serie B
- Super Lig
- Eredivisie
- Liga Portugal
- Jupiler League
- PKO BP Ekstraklasa

Only matches dated `2020-01-01` and later are used by the app.

---

## CSV Formats

### Model 1

The loader accepts flexible column names, but the dataset should contain these fields or equivalent aliases:

- `Date`
- `Home` / `home_team`
- `Away` / `away_team`
- Home goals
- Away goals

### Model 2

Expected standard columns:

- `Div`
- `Date`
- `HomeTeam`
- `AwayTeam`
- `FTHG`
- `FTAG`
- `FTR`

---

## Usage

1. Load CSV files for Model 1.
2. Load `football-data.org` style CSV files for Model 2.
3. Enter your API key and fetch upcoming matches.
4. Review automatic or manual predictions.
5. Click `Geçmiş` / history buttons to view past head-to-head matches.
6. Save predictions and mark results later.

When running as an EXE, app data is stored under `%APPDATA%\MacTahmini\`.

---

## Build the EXE

```bash
pip install pyinstaller
pyinstaller mac_tahmini.spec --noconfirm
```

Output:

`dist/MacTahmini/MacTahmini.exe`

---

## Push to GitHub

```bash
git remote add origin https://github.com/LeventDonmez/Match_Prediction.git
git branch -M main
git push -u origin main
```

---

## License

MIT License. See [LICENSE](LICENSE).
