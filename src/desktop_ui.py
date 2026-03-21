"""
Maç Tahmini - Futbol maç sonucu tahmin uygulaması
CustomTkinter tabanlı masaüstü GUI
"""

import sys
import os
import threading
import queue
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import customtkinter as ctk
from tkinter import filedialog, messagebox
try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAS_DND = True
except ImportError:
    HAS_DND = False

from src.utils.logger import setup_logger
from src.utils.config import Config
from src.football import CSVLoader, StatsCalculator, Predictor, MatchFetcher
from src.football.csv_loader2 import load_csvs as load_csvs2
from src.football.dc_model import DCModel

# ── Tema ayarları ──────────────────────────────────────────────────────────────
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

ACCENT   = "#5865F2"   # Discord benzeri mor-mavi
ACCENT2  = "#57F287"   # Yeşil (başarı)
DANGER   = "#ED4245"   # Kırmızı
BG_DARK  = "#1e1e2e"
BG_MID   = "#2a2a3e"
BG_CARD  = "#313244"
TEXT     = "#cdd6f4"
SUBTEXT  = "#a6adc8"
FONT_MAIN = ("Segoe UI", 13)
FONT_BOLD = ("Segoe UI", 13, "bold")
FONT_BIG  = ("Segoe UI", 16, "bold")
FONT_CODE = ("Cascadia Code", 12)


# ── Servis başlatıcı ───────────────────────────────────────────────────────────

class Services:
    def __init__(self):
        logger = setup_logger("mac-tahmini", level=Config.LOG_LEVEL)
        Config.ensure_directories()

        # Model 1 – Ağırlıklı Poisson + H2H
        self.csv_loader = CSVLoader()
        self.stats: StatsCalculator | None = None
        self.predictor: Predictor | None = None
        self.fetcher: MatchFetcher | None = None

        # Model 2 – Dixon-Coles
        self.dc_model = DCModel()
        self.dc_csv_paths: list[str] = []


# ── Ana pencere ────────────────────────────────────────────────────────────────

class App(ctk.CTk if not HAS_DND else TkinterDnD.Tk):
    """Ana uygulama penceresi."""

    def __init__(self):
        super().__init__()
        self._apply_ctk_theme()

        self.title("Maç Tahmini")
        self.geometry("1200x780")
        self.minsize(900, 600)
        self.configure(bg=BG_DARK)

        # İkon (varsa)
        try:
            icon = Path(__file__).parent.parent / "assets" / "icon.ico"
            if icon.exists():
                self.iconbitmap(str(icon))
        except Exception:
            pass

        # Mesaj kuyruğu (thread → UI)
        self._q: queue.Queue = queue.Queue()

        # Servisler (arka planda yükle)
        self.svc: Services | None = None
        self._build_ui()
        self._start_services()
        self._poll_queue()

    def _apply_ctk_theme(self):
        if not isinstance(self, ctk.CTk):
            # TkinterDnD.Tk kullanıyoruz, CTk tema renklerini manuel ekle
            ctk.set_appearance_mode("dark")
            ctk.set_default_color_theme("blue")

    # ── UI İnşası ──────────────────────────────────────────────────────────────

    def _build_ui(self):
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._build_header()
        self._build_body()
        self._build_statusbar()

    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color=BG_MID, height=60, corner_radius=0)
        hdr.grid(row=0, column=0, sticky="ew")
        hdr.grid_propagate(False)

        ctk.CTkLabel(
            hdr, text="⚽  Maç Tahmini",
            font=ctk.CTkFont("Segoe UI", 18, "bold"),
            text_color=TEXT
        ).pack(side="left", padx=20, pady=12)

        self._status_dot = ctk.CTkLabel(hdr, text="", font=FONT_MAIN, text_color=SUBTEXT)
        self._status_dot.pack(side="right", padx=20)

    def _build_body(self):
        body = ctk.CTkFrame(self, fg_color=BG_DARK, corner_radius=0)
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)

        self._content = ctk.CTkFrame(body, fg_color=BG_DARK, corner_radius=0)
        self._content.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        self._content.grid_rowconfigure(0, weight=1)
        self._content.grid_columnconfigure(0, weight=1)

        self._panels: dict[str, ctk.CTkFrame] = {}
        self._build_football_panel()
        self._panels["football"].grid(row=0, column=0, sticky="nsew")

    # ── ⚽ Futbol Tahmin Paneli ────────────────────────────────────────────────

    def _build_football_panel(self):
        p = ctk.CTkFrame(self._content, fg_color=BG_DARK, corner_radius=0)
        p.grid_rowconfigure(1, weight=1)
        p.grid_columnconfigure(0, weight=1)
        self._panels["football"] = p

        # Üst: Sekme çubuğu (CSV Yükle / Otomatik / Manuel)
        top = ctk.CTkFrame(p, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        self._fb_tab = ctk.StringVar(value="csv")
        for val, lbl in [
            ("csv",     "📂 Veri Yükle"),
            ("loaded",  "📋 Yüklenen CSV'ler"),
            ("model2",  "🧠 Model 2"),
            ("auto",    "🔄 Otomatik"),
            ("manual",  "🎯 Manuel"),
            ("saved",   "💾 Kaydedilenler"),
        ]:
            ctk.CTkRadioButton(
                top, text=lbl, value=val, variable=self._fb_tab,
                font=FONT_MAIN, text_color=TEXT, fg_color=ACCENT,
                command=self._fb_show_tab,
            ).pack(side="left", padx=(0, 16))

        # İçerik çerçevesi
        self._fb_content = ctk.CTkFrame(p, fg_color=BG_DARK, corner_radius=0)
        self._fb_content.grid(row=1, column=0, sticky="nsew")
        self._fb_content.grid_rowconfigure(0, weight=1)
        self._fb_content.grid_columnconfigure(0, weight=1)

        self._fb_panels: dict[str, ctk.CTkFrame] = {}
        self._loaded_csv_files: list[dict] = []   # [{"path", "name", "matches", "teams", "summary"}]

        self._saved_predictions: list[dict] = []   # [{...pred data, "result": None/True/False}]

        self._build_fb_csv_tab()
        self._build_fb_loaded_tab()
        self._build_fb_model2_tab()
        self._build_fb_auto_tab()
        self._build_fb_manual_tab()
        self._build_fb_saved_tab()
        self._fb_show_tab()

        # Kayıtlı CSV'leri ve tahminleri arka planda yükle
        self.after(500,  self._fb_restore_saved_csvs)
        self.after(600,  self._fb_load_saved_predictions)
        self.after(1200, self._restore_dc_csvs)

    def _fb_show_tab(self):
        key = self._fb_tab.get()
        for k, panel in self._fb_panels.items():
            panel.grid_remove()
        self._fb_panels[key].grid(row=0, column=0, sticky="nsew")

    # ── CSV Yükleme Sekmesi ───────────────────────────────────────────────────

    def _build_fb_csv_tab(self):
        p = ctk.CTkFrame(self._fb_content, fg_color=BG_DARK, corner_radius=0)
        p.grid_columnconfigure(0, weight=1)
        p.grid_rowconfigure(3, weight=1)
        self._fb_panels["csv"] = p

        ctk.CTkLabel(p, text="Geçmiş Maç Verisi (CSV)", font=FONT_BIG, text_color=TEXT
                     ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))

        # Sürükle-bırak alanı
        drop = ctk.CTkFrame(p, fg_color=BG_CARD, corner_radius=16,
                            border_width=2, border_color=ACCENT)
        drop.grid(row=1, column=0, columnspan=2, sticky="ew", ipady=20, pady=(0, 12))
        drop.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(drop,
                     text="📂  CSV dosyalarını sürükleyin veya seçin",
                     font=ctk.CTkFont("Segoe UI", 13), text_color=SUBTEXT
                     ).grid(row=0, column=0, pady=(16, 4))
        ctk.CTkLabel(drop,
                     text="Desteklenen format: football-data.co.uk (FTHG/FTAG) veya özel CSV",
                     font=("Segoe UI", 10), text_color=SUBTEXT
                     ).grid(row=1, column=0, pady=(0, 16))

        if HAS_DND:
            drop.drop_target_register(DND_FILES)
            drop.dnd_bind("<<Drop>>", self._fb_on_drop)

        ctk.CTkButton(
            p, text="📂  CSV Dosyası Seç", font=FONT_BOLD,
            fg_color=ACCENT, hover_color="#4752c4",
            corner_radius=10, height=42, width=200,
            command=self._fb_pick_csv,
        ).grid(row=2, column=0, sticky="w", pady=(0, 12))

        self._fb_csv_status = ctk.CTkTextbox(
            p, font=FONT_CODE, fg_color=BG_CARD,
            text_color=ACCENT2, corner_radius=10,
            height=200, state="disabled"
        )
        self._fb_csv_status.grid(row=3, column=0, columnspan=2, sticky="nsew")

    def _fb_on_drop(self, event):
        import re
        paths = re.findall(r'\{([^}]+)\}|(\S+)', event.data)
        files = [a or b for a, b in paths if (a or b).lower().endswith(".csv")]
        if files:
            self._fb_load_csv(files)

    def _fb_pick_csv(self):
        files = filedialog.askopenfilenames(
            title="CSV dosyaları seçin",
            filetypes=[("CSV dosyaları", "*.csv"), ("Tüm dosyalar", "*.*")]
        )
        if files:
            self._fb_load_csv(list(files))

    def _fb_load_csv(self, paths: list):
        if not self.svc:
            return
        self._fb_log(f"{len(paths)} dosya yükleniyor…\n")

        def _run():
            # Her dosyayı ayrı ayrı da yükle (liste için)
            from src.football.csv_loader import CSVLoader as _CL
            from src.football import StatsCalculator, Predictor
            from pathlib import Path as _P

            new_entries = []
            all_paths = paths

            # Mevcut yüklü dosyaları koru
            existing_paths = [e["path"] for e in self._loaded_csv_files]
            combined_paths = existing_paths + [p for p in all_paths if p not in existing_paths]

            result = self.svc.csv_loader.load(combined_paths)

            if result["success"]:
                # Her yeni dosyanın istatistiklerini hesapla
                for p in all_paths:
                    if p in existing_paths:
                        continue
                    tmp = _CL()
                    r = tmp.load([p])
                    if r["success"]:
                        d = tmp.df
                        date_min = str(d["date"].min().date()) if not d["date"].isna().all() else "?"
                        date_max = str(d["date"].max().date()) if not d["date"].isna().all() else "?"
                        leagues  = ", ".join(sorted(d["league"].unique().tolist())[:4])
                        new_entries.append({
                            "path":    p,
                            "name":    _P(p).name,
                            "matches": r["total_matches"],
                            "teams":   len(r["teams"]),
                            "date_range": f"{date_min} – {date_max}",
                            "leagues":    leagues,
                            "over25_pct": f"%{d['over25'].mean()*100:.1f}",
                            "avg_goals":  f"{d['total_goals'].mean():.2f}",
                        })

                self.svc.stats     = StatsCalculator(self.svc.csv_loader.df)
                self.svc.predictor = Predictor(self.svc.stats)

                msg = (
                    f"✅ Toplam veri güncellendi!\n"
                    f"   Toplam maç   : {result['total_matches']:,}\n"
                    f"   Takım sayısı : {len(result['teams'])}\n"
                    f"   Lig(ler)     : {', '.join(result['leagues'][:5])}\n"
                )
                if result["errors"]:
                    uyarilar = [e for e in result["errors"] if "Okunamadı" not in e]
                    if uyarilar:
                        msg += "\nUyarılar:\n" + "\n".join(uyarilar)

                self._q.put(("fb_csv_done", (msg, result["teams"], new_entries)))
            else:
                self._q.put(("fb_csv_done", (f"❌ Hata: {result['errors']}", [], [])))

        threading.Thread(target=_run, daemon=True).start()

    def _fb_log(self, text: str, clear: bool = False):
        self._fb_csv_status.configure(state="normal")
        if clear:
            self._fb_csv_status.delete("1.0", "end")
        self._fb_csv_status.insert("end", text)
        self._fb_csv_status.configure(state="disabled")
        self._fb_csv_status.see("end")

    # ── Yüklenen CSV'ler Sekmesi ──────────────────────────────────────────────

    def _build_fb_loaded_tab(self):
        p = ctk.CTkFrame(self._fb_content, fg_color=BG_DARK, corner_radius=0)
        p.grid_columnconfigure(0, weight=1)
        p.grid_rowconfigure(2, weight=1)
        self._fb_panels["loaded"] = p

        # ── Kayıtlı CSV'ler (kalıcı, her açılışta yüklenir) ──────────────────
        saved_hdr = ctk.CTkFrame(p, fg_color=BG_CARD, corner_radius=10)
        saved_hdr.grid(row=0, column=0, sticky="ew", pady=(0, 6), ipady=4)
        saved_hdr.grid_columnconfigure(0, weight=1)

        top_row = ctk.CTkFrame(saved_hdr, fg_color="transparent")
        top_row.grid(row=0, column=0, sticky="ew", padx=12, pady=(6, 2))
        ctk.CTkLabel(top_row, text="💾 Kayıtlı CSV'ler",
                     font=FONT_BOLD, text_color=ACCENT2
                     ).pack(side="left")
        ctk.CTkLabel(top_row,
                     text="  (uygulama her açıldığında otomatik yüklenir)",
                     font=("Segoe UI", 10), text_color=SUBTEXT
                     ).pack(side="left")

        # Kayıt yolu göstergesi
        from src.utils.config import Config as _C
        self._fb_data_path_lbl = ctk.CTkLabel(
            saved_hdr,
            text=f"📁 Kayıt klasörü: {_C.DATA_DIR}",
            font=("Segoe UI", 9), text_color=SUBTEXT, anchor="w",
        )
        self._fb_data_path_lbl.grid(row=1, column=0, sticky="w", padx=12, pady=(0, 2))

        btn_row = ctk.CTkFrame(saved_hdr, fg_color="transparent")
        btn_row.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 4))
        ctk.CTkButton(
            btn_row, text="🔄 Şimdi Yükle",
            font=("Segoe UI", 11), fg_color=ACCENT, hover_color="#4752c4",
            text_color="white", corner_radius=6, height=28, width=120,
            command=self._fb_reload_saved_now,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            btn_row, text="🗑 Kayıtları Sil",
            font=("Segoe UI", 11), fg_color=BG_MID, hover_color=DANGER,
            text_color=SUBTEXT, corner_radius=6, height=28, width=120,
            command=self._fb_clear_saved_paths,
        ).pack(side="left")

        self._fb_saved_paths_frame = ctk.CTkFrame(saved_hdr, fg_color="transparent")
        self._fb_saved_paths_frame.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 6))

        # ── Şu An Bellekte Yüklü ─────────────────────────────────────────────
        hdr = ctk.CTkFrame(p, fg_color="transparent")
        hdr.grid(row=1, column=0, sticky="ew", pady=(4, 4))
        hdr.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(hdr, text="Şu An Yüklü",
                     font=FONT_BIG, text_color=TEXT
                     ).grid(row=0, column=0, sticky="w")

        self._fb_total_label = ctk.CTkLabel(
            hdr, text="Henüz veri yüklenmedi.",
            font=FONT_MAIN, text_color=SUBTEXT
        )
        self._fb_total_label.grid(row=1, column=0, sticky="w")

        # Dosya listesi (scrollable)
        self._fb_loaded_scroll = ctk.CTkScrollableFrame(
            p, fg_color=BG_CARD, corner_radius=12, label_text=""
        )
        self._fb_loaded_scroll.grid(row=2, column=0, sticky="nsew")
        self._fb_loaded_scroll.grid_columnconfigure(0, weight=1)

        # Hepsini temizle butonu
        ctk.CTkButton(
            p, text="🗑  Tüm Veriyi Temizle",
            font=FONT_MAIN, fg_color=DANGER, hover_color="#c03537",
            corner_radius=10, height=36, width=180,
            command=self._fb_clear_all_csv,
        ).grid(row=3, column=0, sticky="w", pady=(10, 0))

    def _fb_refresh_loaded_tab(self):
        """Yüklenen dosya kartlarını yeniden çizer."""
        # ── Kayıtlı yollar bölümünü güncelle ──────────────────────────────
        for w in self._fb_saved_paths_frame.winfo_children():
            w.destroy()
        from src.utils.config import Config as _Cfg
        saved_paths = _Cfg.load_settings().get("football_csv_paths", [])
        loaded_paths = {e["path"] for e in self._loaded_csv_files}
        if not saved_paths:
            ctk.CTkLabel(
                self._fb_saved_paths_frame,
                text="Kayıtlı CSV yok — CSV yükleyince otomatik kaydedilir.",
                font=("Segoe UI", 10), text_color=SUBTEXT,
            ).pack(anchor="w")
        else:
            for sp in saved_paths:
                row = ctk.CTkFrame(self._fb_saved_paths_frame, fg_color="transparent")
                row.pack(fill="x", pady=1)
                status_icon = "✅" if sp in loaded_paths else "⏳"
                status_txt  = "Yüklü" if sp in loaded_paths else "Bekleniyor"
                ctk.CTkLabel(
                    row, text=f"{status_icon} {status_txt}",
                    font=("Segoe UI", 10),
                    text_color=ACCENT2 if sp in loaded_paths else "#f0a030",
                    width=90, anchor="w",
                ).pack(side="left")
                ctk.CTkLabel(
                    row, text=Path(sp).name,
                    font=("Segoe UI", 10), text_color=TEXT, anchor="w",
                ).pack(side="left")

        # ── Şu an yüklü listesi ────────────────────────────────────────────
        for widget in self._fb_loaded_scroll.winfo_children():
            widget.destroy()

        if not self._loaded_csv_files:
            ctk.CTkLabel(
                self._fb_loaded_scroll,
                text="Henüz CSV yüklenmedi.\n'Veri Yükle' sekmesinden dosya ekleyin.",
                font=FONT_MAIN, text_color=SUBTEXT
            ).grid(row=0, column=0, padx=20, pady=30)
            self._fb_total_label.configure(text="Henüz veri yüklenmedi.")
            return

        total_matches = sum(e["matches"] for e in self._loaded_csv_files)
        total_teams   = len(self.svc.stats.get_all_teams()) if self.svc and self.svc.stats else 0
        self._fb_total_label.configure(
            text=f"Toplam: {len(self._loaded_csv_files)} dosya  |  "
                 f"{total_matches:,} maç  |  {total_teams} takım"
        )

        # Kayıtlı (persist) yollar
        from src.utils.config import Config as _Cfg
        _saved_paths = set(_Cfg.load_settings().get("football_csv_paths", []))

        for i, entry in enumerate(self._loaded_csv_files):
            is_saved = entry["path"] in _saved_paths
            card = ctk.CTkFrame(
                self._fb_loaded_scroll, fg_color=BG_MID, corner_radius=10
            )
            card.grid(row=i, column=0, sticky="ew", pady=4, padx=4)
            card.grid_columnconfigure(1, weight=1)

            # Sol: dosya ikonu + adı
            ctk.CTkLabel(
                card, text="📄", font=ctk.CTkFont("Segoe UI", 20)
            ).grid(row=0, column=0, rowspan=2, padx=(12, 8), pady=10)

            # İsim + "💾 Kayıtlı" rozeti
            name_row = ctk.CTkFrame(card, fg_color="transparent")
            name_row.grid(row=0, column=1, sticky="w", pady=(8, 0))
            ctk.CTkLabel(
                name_row, text=entry["name"],
                font=FONT_BOLD, text_color=TEXT, anchor="w"
            ).pack(side="left")
            if is_saved:
                ctk.CTkLabel(
                    name_row, text="  💾 Kayıtlı",
                    font=("Segoe UI", 11), text_color=ACCENT2, anchor="w"
                ).pack(side="left")

            detail = (
                f"{entry['matches']:,} maç  |  "
                f"{entry['teams']} takım  |  "
                f"{entry['date_range']}  |  "
                f"Ort. gol: {entry['avg_goals']}  |  "
                f"Over 2.5: {entry['over25_pct']}"
            )
            ctk.CTkLabel(
                card, text=detail,
                font=("Segoe UI", 11), text_color=SUBTEXT, anchor="w"
            ).grid(row=1, column=1, sticky="w", pady=(0, 8))

            ctk.CTkLabel(
                card, text=f"📁 {entry['leagues']}",
                font=("Segoe UI", 10), text_color=SUBTEXT, anchor="w"
            ).grid(row=2, column=1, sticky="w", pady=(0, 8))

            # Sil butonu
            ctk.CTkButton(
                card, text="✕", width=32, height=32,
                fg_color=BG_CARD, hover_color=DANGER,
                text_color=SUBTEXT, corner_radius=6, font=FONT_BOLD,
                command=lambda idx=i: self._fb_remove_csv(idx)
            ).grid(row=0, column=2, rowspan=3, padx=12)

    def _fb_remove_csv(self, index: int):
        """Belirli bir CSV'yi listeden kaldır ve istatistikleri yeniden hesapla."""
        if not self.svc or index >= len(self._loaded_csv_files):
            return
        removed = self._loaded_csv_files.pop(index)
        self._fb_log(f"Kaldırıldı: {removed['name']}\n", clear=True)
        self._fb_save_csv_list()

        remaining = [e["path"] for e in self._loaded_csv_files]
        if remaining:
            def _run():
                from src.football import StatsCalculator, Predictor
                result = self.svc.csv_loader.load(remaining)
                if result["success"]:
                    self.svc.stats     = StatsCalculator(self.svc.csv_loader.df)
                    self.svc.predictor = Predictor(self.svc.stats)
                    self._q.put(("fb_csv_done", (
                        f"✅ {result['total_matches']:,} maç kaldı.",
                        result["teams"], []
                    )))
            threading.Thread(target=_run, daemon=True).start()
        else:
            self.svc.stats     = None
            self.svc.predictor = None
            self._fb_refresh_loaded_tab()
            self._fb_update_team_menus(["— Önce CSV yükleyin —"])

    def _fb_clear_all_csv(self):
        if messagebox.askyesno("Onayla", "Tüm yüklenen veriler silinsin mi?"):
            self._loaded_csv_files.clear()
            if self.svc:
                self.svc.stats     = None
                self.svc.predictor = None
            self._fb_refresh_loaded_tab()
            self._fb_update_team_menus(["— Önce CSV yükleyin —"])
            self._fb_log("Tüm veriler temizlendi.\n", clear=True)
            self._fb_save_csv_list()

    # ── CSV Kalıcı Kayıt / Yükleme ────────────────────────────────────────────

    def _fb_save_csv_list(self):
        """Yüklü CSV yollarını ayar dosyasına kaydet."""
        from src.utils.config import Config
        settings = Config.load_settings()
        settings["football_csv_paths"] = [e["path"] for e in self._loaded_csv_files]
        Config.save_settings(settings)

    def _fb_restore_saved_csvs(self):
        """Uygulama açılışında kayıtlı CSV'leri otomatik yükle."""
        from src.utils.config import Config
        try:
            settings = Config.load_settings()
            paths    = settings.get("football_csv_paths", [])
            existing = [p for p in paths if Path(p).exists()]
            missing  = [p for p in paths if not Path(p).exists()]
        except Exception as e:
            self._fb_log(f"⚠ Ayar dosyası okunamadı: {e}\n")
            return

        # Kayıtlı yollar listesini her halükarda göster
        self._fb_refresh_loaded_tab()

        if missing:
            self._fb_log(
                f"⚠ {len(missing)} CSV dosyası bulunamadı (taşınmış/silinmiş):\n"
                + "\n".join(f"  • {p}" for p in missing) + "\n"
            )

        if not existing:
            return

        # Servisler hazır değilse sessizce tekrar dene (max 30 s)
        if not self.svc:
            if not hasattr(self, "_restore_retries"):
                self._restore_retries = 0
            self._restore_retries += 1
            if self._restore_retries < 30:
                self.after(1000, self._fb_restore_saved_csvs)
            else:
                self._fb_log("⚠ Servisler hazırlanamadı, CSV otomatik yüklenemedi.\n")
            return

        self._restore_retries = 0
        self._fb_log(f"💾 Kayıtlı {len(existing)} CSV yükleniyor…\n")
        self._fb_load_csv(existing)

    def _fb_reload_saved_now(self):
        """Kayıtlı CSV'leri manuel olarak hemen yükle."""
        from src.utils.config import Config
        paths = Config.load_settings().get("football_csv_paths", [])
        existing = [p for p in paths if Path(p).exists()]
        if not existing:
            messagebox.showinfo("Bilgi", "Kayıtlı CSV bulunamadı.")
            return
        if not self.svc:
            messagebox.showwarning("Uyarı", "Servisler henüz hazırlanıyor, biraz bekleyin.")
            return
        self._fb_load_csv(existing)

    def _fb_clear_saved_paths(self):
        """Kayıtlı yollar listesini temizle (CSV'leri silmez)."""
        if not messagebox.askyesno("Onayla",
                "Kayıtlı CSV listesi temizlensin mi?\n(Dosyalar silinmez, sadece otomatik yükleme iptal olur.)"):
            return
        from src.utils.config import Config
        s = Config.load_settings()
        s["football_csv_paths"] = []
        Config.save_settings(s)
        self._fb_refresh_loaded_tab()

    # ── Model 2 CSV Yönetim Sekmesi ───────────────────────────────────────────

    def _build_fb_model2_tab(self):
        p = ctk.CTkFrame(self._fb_content, fg_color=BG_DARK, corner_radius=0)
        p.grid_columnconfigure(0, weight=1)
        p.grid_rowconfigure(3, weight=1)
        self._fb_panels["model2"] = p

        ctk.CTkLabel(p, text="🧠 Model 2 — Dixon-Coles (football-data.org CSV'leri)",
                     font=FONT_BIG, text_color=ACCENT,
                     ).grid(row=0, column=0, sticky="w", pady=(0, 12))

        # ── Durum kartı ───────────────────────────────────────────────────────
        status_card = ctk.CTkFrame(p, fg_color=BG_CARD, corner_radius=12)
        status_card.grid(row=1, column=0, sticky="ew", pady=(0, 10), ipady=8)
        status_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(status_card, text="Model durumu:",
                     font=FONT_BOLD, text_color=SUBTEXT,
                     ).grid(row=0, column=0, padx=14, pady=6, sticky="w")
        self._m2_status_lbl = ctk.CTkLabel(
            status_card, text="CSV yüklenmedi", font=FONT_MAIN, text_color=SUBTEXT, anchor="w",
        )
        self._m2_status_lbl.grid(row=0, column=1, padx=4, pady=6, sticky="ew")

        ctk.CTkLabel(status_card, text="Önbellek:",
                     font=FONT_BOLD, text_color=SUBTEXT,
                     ).grid(row=1, column=0, padx=14, pady=4, sticky="w")
        self._m2_cache_lbl = ctk.CTkLabel(
            status_card, text="—", font=FONT_MAIN, text_color=SUBTEXT, anchor="w",
        )
        self._m2_cache_lbl.grid(row=1, column=1, padx=4, pady=4, sticky="ew")

        # ── Butonlar ──────────────────────────────────────────────────────────
        btn_row = ctk.CTkFrame(p, fg_color="transparent")
        btn_row.grid(row=2, column=0, sticky="w", pady=(0, 10))

        ctk.CTkButton(
            btn_row, text="📂 CSV Yükle",
            font=FONT_BOLD, fg_color=ACCENT, hover_color="#4752c4",
            corner_radius=10, height=40, command=self._dc_load_csvs,
        ).pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            btn_row, text="🔄 Yeniden Eğit",
            font=FONT_MAIN, fg_color=BG_CARD, hover_color=BG_MID,
            text_color=TEXT, corner_radius=10, height=40,
            command=self._dc_retrain,
        ).pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            btn_row, text="🗑 Temizle",
            font=FONT_MAIN, fg_color=BG_CARD, hover_color=DANGER,
            text_color=TEXT, corner_radius=10, height=40,
            command=self._dc_clear_csvs,
        ).pack(side="left", padx=(0, 10))

        # ── CSV listesi ───────────────────────────────────────────────────────
        self._m2_scroll = ctk.CTkScrollableFrame(
            p, fg_color=BG_CARD, corner_radius=12, label_text="Yüklü CSV'ler",
            label_font=FONT_BOLD, label_fg_color=BG_MID, label_text_color=TEXT,
        )
        self._m2_scroll.grid(row=3, column=0, sticky="nsew")
        self._m2_scroll.grid_columnconfigure(0, weight=1)

    def _m2_refresh_list(self):
        """Model 2 CSV listesini yenile."""
        for w in self._m2_scroll.winfo_children():
            w.destroy()
        paths = getattr(self.svc, "dc_csv_paths", []) if self.svc else []
        if not paths:
            ctk.CTkLabel(self._m2_scroll,
                         text="Henüz CSV yüklenmedi. '📂 CSV Yükle' ile seçin.",
                         font=FONT_MAIN, text_color=SUBTEXT,
                         ).grid(row=0, column=0, sticky="w", padx=14, pady=12)
            return
        for i, path in enumerate(paths):
            row_f = ctk.CTkFrame(self._m2_scroll, fg_color=BG_MID, corner_radius=8)
            row_f.grid(row=i, column=0, sticky="ew", padx=4, pady=2)
            row_f.grid_columnconfigure(0, weight=1)
            exists  = Path(path).exists()
            icon    = "✅" if exists else "❌"
            name    = Path(path).name
            ctk.CTkLabel(row_f, text=f"{icon}  {name}",
                         font=FONT_MAIN, text_color=TEXT if exists else DANGER,
                         anchor="w",
                         ).grid(row=0, column=0, sticky="w", padx=10, pady=4)
            ctk.CTkLabel(row_f, text=path,
                         font=("Segoe UI", 10), text_color=SUBTEXT, anchor="w",
                         ).grid(row=1, column=0, sticky="w", padx=10, pady=(0, 4))

    def _m2_update_status(self):
        """Durum etiketini güncelle (model hazır bilgisi)."""
        if not self.svc or not self.svc.dc_model.ready:
            self._m2_status_lbl.configure(text="CSV yüklenmedi veya eğitim bekleniyor",
                                          text_color=SUBTEXT)
            return
        m = self.svc.dc_model
        self._m2_status_lbl.configure(
            text=f"✅ Hazır — {m.n_matches:,} maç, {m.n_teams} takım, {len(m.leagues)} lig",
            text_color=ACCENT2,
        )
        # Aynı bilgiyi auto tab status label'ına da yansıt
        self._dc_status_lbl.configure(
            text=f"✅ Hazır — {m.n_matches:,} maç, {m.n_teams} takım",
            text_color=ACCENT2,
        )

    def _dc_retrain(self):
        """Önbelleği atlayarak yeniden eğit."""
        paths = getattr(self.svc, "dc_csv_paths", []) if self.svc else []
        if not paths:
            messagebox.showwarning("Uyarı", "Önce CSV yükleyin.")
            return
        self._m2_status_lbl.configure(text="⏳ Yeniden eğitiliyor…", text_color=SUBTEXT)
        self._dc_status_lbl.configure(text="⏳ Yeniden eğitiliyor…", text_color=SUBTEXT)
        self._dc_fit_in_thread(paths, force=True)

    # ── Otomatik Tahmin Sekmesi ───────────────────────────────────────────────

    def _build_fb_auto_tab(self):
        p = ctk.CTkFrame(self._fb_content, fg_color=BG_DARK, corner_radius=0)
        p.grid_columnconfigure(0, weight=1)
        p.grid_columnconfigure(1, weight=1)
        p.grid_rowconfigure(5, weight=1)
        self._fb_panels["auto"] = p

        ctk.CTkLabel(p, text="Otomatik Tahmin (football-data.org)",
                     font=FONT_BIG, text_color=TEXT,
                     ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

        # ── Satır 1: API key + gün seçimi ───────────────────────────────────
        cfg = ctk.CTkFrame(p, fg_color=BG_CARD, corner_radius=12)
        cfg.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 8), ipady=6)
        cfg.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(cfg, text="API Anahtarı:", font=FONT_MAIN, text_color=SUBTEXT,
                     ).grid(row=0, column=0, padx=12, pady=4, sticky="w")
        self._fb_api_key = ctk.CTkEntry(
            cfg, placeholder_text="football-data.org API anahtarınız",
            font=FONT_MAIN, fg_color=BG_MID, text_color=TEXT,
            show="*", corner_radius=8, height=34,
        )
        self._fb_api_key.grid(row=0, column=1, padx=(0, 8), pady=4, sticky="ew")
        ctk.CTkButton(
            cfg, text="Test Et", font=FONT_MAIN,
            fg_color=BG_MID, hover_color=BG_DARK, text_color=TEXT,
            corner_radius=8, height=34, width=80, command=self._fb_test_api,
        ).grid(row=0, column=2, padx=(0, 12), pady=4)

        ctk.CTkLabel(cfg, text="Gün sayısı:", font=FONT_MAIN, text_color=SUBTEXT,
                     ).grid(row=1, column=0, padx=12, pady=4, sticky="w")
        self._fb_days = ctk.CTkSlider(cfg, from_=1, to=14, number_of_steps=13)
        self._fb_days.set(7)
        self._fb_days.grid(row=1, column=1, padx=(0, 8), pady=4, sticky="ew")
        self._fb_days_lbl = ctk.CTkLabel(cfg, text="7 gün", font=FONT_MAIN, text_color=TEXT, width=60)
        self._fb_days_lbl.grid(row=1, column=2, padx=(0, 12))
        self._fb_days.configure(command=lambda v: self._fb_days_lbl.configure(text=f"{int(v)} gün"))

        # ── Satır 2: Model 2 durum çubuğu ───────────────────────────────────
        m2_cfg = ctk.CTkFrame(p, fg_color=BG_CARD, corner_radius=10)
        m2_cfg.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(0, 8), ipady=4)
        m2_cfg.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(m2_cfg, text="🧠 Model 2:",
                     font=FONT_BOLD, text_color=ACCENT,
                     ).grid(row=0, column=0, padx=12, pady=4, sticky="w")
        self._dc_status_lbl = ctk.CTkLabel(
            m2_cfg, text="CSV yüklenmedi  —  'Model 2' sekmesinden yükleyin",
            font=FONT_MAIN, text_color=SUBTEXT, anchor="w",
        )
        self._dc_status_lbl.grid(row=0, column=1, padx=4, pady=4, sticky="ew")
        ctk.CTkButton(
            m2_cfg, text="🧠 Model 2 →", font=("Segoe UI", 11),
            fg_color=BG_MID, hover_color=ACCENT, text_color=TEXT,
            corner_radius=8, height=30, width=110,
            command=lambda: (self._fb_tab.set("model2"), self._fb_show_tab()),
        ).grid(row=0, column=2, padx=(0, 10), pady=4)

        # ── Satır 3: Butonlar ────────────────────────────────────────────────
        btn_row = ctk.CTkFrame(p, fg_color="transparent")
        btn_row.grid(row=3, column=0, columnspan=2, sticky="w", pady=(0, 8))

        ctk.CTkButton(
            btn_row, text="🔄  Yaklaşan Maçları Çek & Tahmin Et",
            font=FONT_BOLD, fg_color=ACCENT, hover_color="#4752c4",
            corner_radius=10, height=40, command=self._fb_fetch_and_predict,
        ).pack(side="left", padx=(0, 10))
        ctk.CTkButton(
            btn_row, text="💾  Tümünü Kaydet",
            font=FONT_MAIN, fg_color=BG_CARD, hover_color=BG_MID,
            text_color=TEXT, corner_radius=10, height=40,
            command=self._fb_save_auto_predictions,
        ).pack(side="left", padx=(0, 10))
        self._fb_auto_status_lbl = ctk.CTkLabel(
            btn_row, text="", font=FONT_MAIN, text_color=SUBTEXT,
        )
        self._fb_auto_status_lbl.pack(side="left")

        # ── Satır 4: Sıralama seçenekleri ───────────────────────────────────
        sort_row = ctk.CTkFrame(p, fg_color="transparent")
        sort_row.grid(row=4, column=0, columnspan=2, sticky="w", pady=(0, 4))
        ctk.CTkLabel(sort_row, text="Sırala:", font=FONT_MAIN, text_color=SUBTEXT,
                     ).pack(side="left", padx=(0, 8))
        self._fb_auto_sort = ctk.StringVar(value="confidence")
        for val, lbl in [("confidence", "📊 Güvene Göre"), ("date", "📅 Tarihe Göre")]:
            ctk.CTkRadioButton(
                sort_row, text=lbl, value=val, variable=self._fb_auto_sort,
                font=FONT_MAIN, text_color=TEXT, fg_color=ACCENT,
                command=self._fb_resort_both_models,
            ).pack(side="left", padx=(0, 14))

        # ── Satır 5: İki model yan yana ─────────────────────────────────────
        # Model 1
        m1_frame = ctk.CTkFrame(p, fg_color=BG_MID, corner_radius=10)
        m1_frame.grid(row=5, column=0, sticky="nsew", padx=(0, 4), pady=2)
        m1_frame.grid_columnconfigure(0, weight=1)
        m1_frame.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(m1_frame,
                     text="📊 Model 1 — Ağırlıklı Poisson + H2H",
                     font=FONT_BOLD, text_color=TEXT,
                     ).grid(row=0, column=0, sticky="w", padx=10, pady=(8, 4))

        self._fb_auto_scroll = ctk.CTkScrollableFrame(
            m1_frame, fg_color=BG_CARD, corner_radius=8,
        )
        self._fb_auto_scroll.grid(row=1, column=0, sticky="nsew", padx=4, pady=(0, 4))
        self._fb_auto_scroll.grid_columnconfigure(0, weight=1)

        # Model 2
        m2_frame = ctk.CTkFrame(p, fg_color=BG_MID, corner_radius=10)
        m2_frame.grid(row=5, column=1, sticky="nsew", padx=(4, 0), pady=2)
        m2_frame.grid_columnconfigure(0, weight=1)
        m2_frame.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(m2_frame,
                     text="🧠 Model 2 — Dixon-Coles + H2H",
                     font=FONT_BOLD, text_color=ACCENT,
                     ).grid(row=0, column=0, sticky="w", padx=10, pady=(8, 4))

        self._fb_auto_scroll2 = ctk.CTkScrollableFrame(
            m2_frame, fg_color=BG_CARD, corner_radius=8,
        )
        self._fb_auto_scroll2.grid(row=1, column=0, sticky="nsew", padx=4, pady=(0, 4))
        self._fb_auto_scroll2.grid_columnconfigure(0, weight=1)

        self._fb_auto_predictions:  list[dict] = []
        self._fb_auto_predictions2: list[dict] = []

    def _fb_test_api(self):
        key = self._fb_api_key.get().strip()
        if not key:
            messagebox.showwarning("Uyarı", "API anahtarı girin.")
            return
        self._fb_set_auto("API test ediliyor…")

        def _run():
            from src.football import MatchFetcher
            fetcher = MatchFetcher(key)
            result  = fetcher.check_api_key()
            self._q.put(("fb_auto_msg",
                         f"✅ {result['message']}" if result["valid"]
                         else f"❌ {result['message']}"))

        threading.Thread(target=_run, daemon=True).start()

    def _fb_fetch_and_predict(self):
        key = self._fb_api_key.get().strip()
        if not key:
            messagebox.showwarning("Uyarı", "Önce API anahtarı girin.")
            return
        if not self.svc or not self.svc.predictor:
            messagebox.showwarning("Uyarı", "Önce CSV verisini yükleyin (Veri Yükle sekmesi).")
            return

        days  = int(self._fb_days.get())
        teams = self.svc.stats.get_all_teams()
        # M2 takımlarını da ekle (API fuzzy match için)
        if self.svc.dc_model.ready:
            dc_teams = self.svc.dc_model.known_teams()
            all_teams = list(set(teams) | dc_teams)
        else:
            all_teams = teams
        self._fb_auto_status_lbl.configure(
            text=f"Çekiliyor… ({days} gün, {len(all_teams)} takım)")
        self._fb_clear_auto_cards()
        if self.svc.dc_model.ready:
            self._fb_set_auto2("⏳ Model 2 tahminleri hesaplanıyor…")
        else:
            self._fb_set_auto2("ℹ️  Model 2 için CSV yükleyin.")

        def _run():
            import datetime
            from src.football import MatchFetcher
            fetcher = MatchFetcher(key)
            self.svc.fetcher = fetcher
            matches = fetcher.fetch_upcoming(all_teams, days_ahead=days)

            if not matches:
                self._q.put(("fb_auto_msg", "Eşleşen maç bulunamadı.\n"
                             "CSV'deki takım adları API adlarıyla uyuşmuyor olabilir."))
                self._q.put(("fb_auto_preds2", []))
                return

            # ── Model 1 tahminleri ────────────────────────────────────────
            def _make_pred_dict(m, pred, rp, suffix=""):
                return {
                    "id":                f"{m['home']}_vs_{m['away']}_{m.get('date','?')}{suffix}",
                    "saved_at":          datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "match_date":        m.get("date", "?"),
                    "league":            m.get("league", ""),
                    "home":              m["home"],
                    "away":              m["away"],
                    "expected_home":     round(pred["expected_home"], 2),
                    "expected_away":     round(pred["expected_away"], 2),
                    "ou_verdict":        pred["ou_verdict"],
                    "ou_confidence":     pred["ou_confidence"],
                    "ou_h2h_note":       pred.get("ou_h2h_note", ""),
                    "prob_over":         round(pred["prob_over"], 4),
                    "prob_under":        round(pred["prob_under"], 4),
                    "expected_total":    round(pred["expected_total"], 2),
                    "result_verdict":    pred.get("result_verdict", ""),
                    "result_confidence": pred.get("result_confidence", ""),
                    "h2h_note":          pred.get("h2h_note", ""),
                    "prob_home_win":     round(pred.get("prob_home_win", 0), 4),
                    "prob_draw":         round(pred.get("prob_draw", 0), 4),
                    "prob_away_win":     round(pred.get("prob_away_win", 0), 4),
                    "ou_result":         None,
                    "match_result":      None,
                }

            m1_preds = []
            for m in matches:
                pred_obj = self.svc.predictor.predict(m["home"], m["away"])
                if pred_obj:
                    rp = pred_obj.result_pred
                    flat = {
                        "expected_home":     pred_obj.expected_home,
                        "expected_away":     pred_obj.expected_away,
                        "expected_total":    pred_obj.expected_total,
                        "ou_verdict":        pred_obj.verdict,
                        "ou_confidence":     pred_obj.confidence,
                        "ou_h2h_note":       pred_obj.ou_h2h_note,
                        "prob_over":         pred_obj.prob_over25,
                        "prob_under":        pred_obj.prob_under25,
                        "result_verdict":    rp.verdict        if rp else "",
                        "result_confidence": rp.confidence     if rp else "",
                        "h2h_note":          rp.h2h_note       if rp else "",
                        "prob_home_win":     rp.prob_home_win  if rp else 0,
                        "prob_draw":         rp.prob_draw      if rp else 0,
                        "prob_away_win":     rp.prob_away_win  if rp else 0,
                    }
                    m1_preds.append(_make_pred_dict(m, flat, rp, "_m1"))

            self._q.put(("fb_auto_preds", m1_preds))

            # ── Model 2 tahminleri (Dixon-Coles) ─────────────────────────
            if not self.svc.dc_model.ready:
                self._q.put(("fb_auto_preds2", []))
                return

            dc_known     = self.svc.dc_model.known_teams()
            dc_known_low = {t.lower(): t for t in dc_known}
            m2_preds = []
            for m in matches:
                home_dc = MatchFetcher._fuzzy_find(m["home"], dc_known_low)
                away_dc = MatchFetcher._fuzzy_find(m["away"], dc_known_low)
                if not home_dc or not away_dc or home_dc == away_dc:
                    continue
                dc_result = self.svc.dc_model.predict(home_dc, away_dc)
                if "error" in dc_result:
                    continue
                m2_preds.append(_make_pred_dict(
                    {**m, "home": home_dc, "away": away_dc},
                    dc_result, None, "_m2",
                ))

            self._q.put(("fb_auto_preds2", m2_preds))

        threading.Thread(target=_run, daemon=True).start()

    def _fb_clear_auto_cards(self):
        for w in self._fb_auto_scroll.winfo_children():
            w.destroy()

    def _fb_clear_auto_cards2(self):
        for w in self._fb_auto_scroll2.winfo_children():
            w.destroy()

    def _fb_resort_both_models(self):
        self._fb_render_auto_cards(self._fb_auto_predictions)
        self._fb_render_auto_cards2(self._fb_auto_predictions2)

    def _fb_set_auto(self, msg: str):
        """Yalnızca durum mesajı göster (API test vb.)."""
        self._fb_clear_auto_cards()
        ctk.CTkLabel(
            self._fb_auto_scroll, text=msg,
            font=FONT_MAIN, text_color=SUBTEXT,
            justify="left", wraplength=500,
        ).grid(row=0, column=0, sticky="w", padx=16, pady=16)
        self._fb_auto_status_lbl.configure(text="")

    def _fb_set_auto2(self, msg: str):
        self._fb_clear_auto_cards2()
        ctk.CTkLabel(
            self._fb_auto_scroll2, text=msg,
            font=FONT_MAIN, text_color=SUBTEXT,
            justify="left", wraplength=500,
        ).grid(row=0, column=0, sticky="w", padx=16, pady=16)

    # ── Model 2 CSV yönetimi ──────────────────────────────────────────────────

    def _dc_load_csvs(self):
        paths = filedialog.askopenfilenames(
            title="Model 2 CSV'lerini Seçin",
            filetypes=[("CSV dosyaları", "*.csv"), ("Tüm dosyalar", "*.*")],
        )
        if not paths:
            return
        self.svc.dc_csv_paths = list(paths)
        self._save_dc_csv_list()
        self._m2_refresh_list()
        self._dc_fit_in_thread(list(paths))

    def _dc_fit_in_thread(self, paths: list[str], force: bool = False):
        """Önbellekten yükle; yoksa eğit ve önbelleğe kaydet."""
        cache_file = str(Config.DC_CACHE_FILE)
        msg_lbl    = self._dc_status_lbl

        def _run():
            try:
                # ── Önbellek kontrolü ─────────────────────────────────────
                if not force:
                    model_check = DCModel()
                    if model_check.load_cache(cache_file, paths):
                        self.svc.dc_model = model_check
                        # H2H için df'yi de yükle (arka planda, hafif)
                        df, _ = load_csvs2(paths)
                        self.svc.dc_model._df = df
                        self._q.put(("dc_fit_done", (True, "cache")))
                        return

                # ── Önbellek yok / geçersiz → eğit ───────────────────────
                self._q.put(("dc_fit_status", "⏳ CSV okunuyor…"))
                df, errs = load_csvs2(paths)
                if df.empty:
                    self._q.put(("dc_fit_done", (False, f"Veri yüklenemedi: {errs}")))
                    return

                self._q.put(("dc_fit_status",
                             f"⏳ Model eğitiliyor… ({len(df):,} maç)"))
                self.svc.dc_model = DCModel()
                self.svc.dc_model.fit(df)
                self.svc.dc_model.save_cache(cache_file, paths)
                self._q.put(("dc_fit_done", (True, "")))

            except Exception as ex:
                self._q.put(("dc_fit_done", (False, str(ex))))

        threading.Thread(target=_run, daemon=True).start()

    def _dc_clear_csvs(self):
        self.svc.dc_csv_paths = []
        self.svc.dc_model = DCModel()
        self._save_dc_csv_list()
        _msg = "CSV yüklenmedi"
        self._dc_status_lbl.configure(text=_msg, text_color=SUBTEXT)
        if hasattr(self, "_m2_status_lbl"):
            self._m2_status_lbl.configure(text=_msg, text_color=SUBTEXT)
            self._m2_cache_lbl.configure(text="—", text_color=SUBTEXT)
            self._m2_refresh_list()
        self._fb_clear_auto_cards2()
        self._fb_auto_predictions2 = []

    def _save_dc_csv_list(self):
        try:
            cfg = Config.load_settings()
            cfg["dc_csv_paths"] = self.svc.dc_csv_paths
            Config.save_settings(cfg)
        except Exception:
            pass

    def _restore_dc_csvs(self):
        try:
            cfg = Config.load_settings()
            paths = cfg.get("dc_csv_paths", [])
            existing = [p for p in paths if Path(p).exists()]
            if not existing:
                return
            self.svc.dc_csv_paths = existing
            self._dc_status_lbl.configure(text="⏳ Model yükleniyor…", text_color=SUBTEXT)
            if hasattr(self, "_m2_status_lbl"):
                self._m2_status_lbl.configure(text="⏳ Model yükleniyor…", text_color=SUBTEXT)
                self._m2_refresh_list()
            self._dc_fit_in_thread(existing)
        except Exception:
            pass

    # Renk sabitleri
    _COLOR_OVER   = "#3ddc84"   # yeşil
    _COLOR_UNDER  = "#e05252"   # kırmızı
    _COLOR_HIGH   = "#3ddc84"   # güven yüksek → yeşil
    _COLOR_MID    = "#f0a030"   # güven orta  → turuncu
    _COLOR_LOW    = "#e05252"   # güven düşük → kırmızı

    def _conf_color(self, conf: str) -> str:
        return {
            "Yüksek": self._COLOR_HIGH,
            "Orta":   self._COLOR_MID,
            "Düşük":  self._COLOR_LOW,
        }.get(conf, SUBTEXT)

    def _fb_render_auto_cards(self, preds: list[dict]):
        """Model 1 kartlarını çiz."""
        self._fb_clear_auto_cards()
        sort_val = (self._fb_auto_sort.get()
                    if hasattr(self, "_fb_auto_sort") else "confidence")
        sort_label = "tarihe göre sıralandı" if sort_val == "date" else "güvene göre sıralandı"
        self._fb_auto_status_lbl.configure(text=f"{len(preds)} maç  ({sort_label})")
        self._fb_render_cards_into(self._fb_auto_scroll, preds)

    def _fb_render_auto_cards2(self, preds: list[dict]):
        """Model 2 kartlarını sağ kolona çiz (aynı kart stili)."""
        self._fb_clear_auto_cards2()
        if not preds:
            return
        self._fb_render_cards_into(self._fb_auto_scroll2, preds)

    def _fb_show_h2h_popup(self, home: str, away: str):
        """Geçmiş H2H maç sonuçlarını tarihleriyle pop-up'ta gösterir."""
        matches = []
        # Önce StatsCalculator (Model 1)
        if self.svc and self.svc.stats:
            try:
                h2h = self.svc.stats.head_to_head(home, away)
                matches = h2h.get("all_matches", [])
            except Exception:
                pass
        # Yoksa DCModel (Model 2)
        if not matches and self.svc and self.svc.dc_model.ready:
            try:
                matches = self.svc.dc_model.get_h2h_matches_list(home, away)
            except Exception:
                pass
        # Yoksa fuzzy eşleme dene (API adı farklı olabilir)
        if not matches and self.svc and self.svc.dc_model.ready:
            try:
                dc_known = self.svc.dc_model.known_teams()
                dc_lower = {t.lower(): t for t in dc_known}
                home_dc = MatchFetcher._fuzzy_find(home, dc_lower)
                away_dc = MatchFetcher._fuzzy_find(away, dc_lower)
                if home_dc and away_dc:
                    matches = self.svc.dc_model.get_h2h_matches_list(home_dc, away_dc)
            except Exception:
                pass

        pop = ctk.CTkToplevel(self)
        pop.title(f"Geçmiş Maçlar: {home} vs {away}")
        pop.geometry("480x400")
        pop.configure(fg_color=BG_DARK)
        pop.transient(self)

        # Başlık
        t = ctk.CTkLabel(pop, text=f"📊 {home} vs {away}", font=FONT_BOLD, text_color=TEXT)
        t.pack(pady=(12, 4))

        if not matches:
            ctk.CTkLabel(pop, text="Geçmiş maç verisi bulunamadı.",
                         font=FONT_MAIN, text_color=SUBTEXT).pack(pady=20)
            ctk.CTkButton(pop, text="Kapat", command=pop.destroy).pack(pady=10)
            return

        # Scrollable liste
        frame = ctk.CTkScrollableFrame(pop, fg_color=BG_MID, corner_radius=8)
        frame.pack(fill="both", expand=True, padx=12, pady=8)

        for m in matches:
            dt = m.get("date", "?")
            h, a = m.get("home", "?"), m.get("away", "?")
            score = m.get("score", "-")
            row = ctk.CTkFrame(frame, fg_color=BG_CARD, corner_radius=6)
            row.pack(fill="x", pady=2, padx=2)
            ctk.CTkLabel(row, text=f"📅 {dt}  ·  {h} vs {a}  →  {score}",
                         font=("Segoe UI", 11), text_color=TEXT).pack(anchor="w", padx=10, pady=6)

        ctk.CTkButton(pop, text="Kapat", command=pop.destroy).pack(pady=10)

    def _fb_render_cards_into(self, scroll_frame, preds: list[dict]):
        """Herhangi bir scrollable frame'e kart listesi çizer (hem M1 hem M2 kullanır)."""
        sort_val = getattr(self, "_fb_auto_sort", None)
        sort_val = sort_val.get() if sort_val else "confidence"

        if sort_val == "date":
            sorted_preds = sorted(preds, key=lambda x: x.get("match_date", ""))
        else:
            sorted_preds = sorted(
                preds, key=lambda x: abs(x.get("prob_over", 0.5) - 0.5), reverse=True,
            )

        existing_ids = {p["id"] for p in self._saved_predictions}

        for i, pred in enumerate(sorted_preds):
            card = ctk.CTkFrame(scroll_frame, fg_color=BG_MID, corner_radius=10)
            card.grid(row=i, column=0, sticky="ew", padx=4, pady=3, ipady=3)
            card.grid_columnconfigure(0, weight=1)

            def _on_match_click(e, h=pred["home"], a=pred["away"]):
                self._fb_show_h2h_popup(h, a)

            # Üst: tarih + lig (tıklanabilir)
            hdr = ctk.CTkFrame(card, fg_color="transparent")
            hdr.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=(6, 1))
            hdr.bind("<Button-1>", _on_match_click)
            hdr.configure(cursor="hand2")
            ctk.CTkLabel(hdr, text=f"📅 {pred['match_date']}",
                         font=("Segoe UI", 10), text_color=SUBTEXT).pack(side="left")
            if pred.get("league"):
                ctk.CTkLabel(hdr, text=f"  [{pred['league']}]",
                             font=("Segoe UI", 10, "bold"), text_color=ACCENT).pack(side="left")
            for w in hdr.winfo_children():
                w.bind("<Button-1>", _on_match_click)
                w.configure(cursor="hand2")

            # Takımlar (tıklanabilir)
            teams_lbl = ctk.CTkLabel(card, text=f"{pred['home']}  vs  {pred['away']}",
                         font=FONT_BOLD, text_color=TEXT, anchor="w", cursor="hand2")
            teams_lbl.grid(row=1, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 2))
            teams_lbl.bind("<Button-1>", _on_match_click)

            # Beklenen gol
            ctk.CTkLabel(card,
                         text=(f"Beklenen: {pred['expected_home']:.2f} – "
                               f"{pred['expected_away']:.2f}  "
                               f"(top. {pred['expected_total']:.2f})"),
                         font=("Segoe UI", 10), text_color=SUBTEXT, anchor="w",
                         ).grid(row=2, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 1))

            # O/U satırı
            ou_row = ctk.CTkFrame(card, fg_color="transparent")
            ou_row.grid(row=3, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 1))
            is_over     = pred["ou_verdict"] == "OVER 2.5"
            ou_col      = self._COLOR_OVER  if is_over else self._COLOR_UNDER
            conf_col    = self._conf_color(pred["ou_confidence"])
            ctk.CTkLabel(ou_row, text=pred["ou_verdict"],
                         font=FONT_BOLD, text_color=ou_col).pack(side="left")
            ctk.CTkLabel(ou_row, text=f"  Over %{pred['prob_over']*100:.1f}",
                         font=FONT_MAIN, text_color=self._COLOR_OVER).pack(side="left")
            ctk.CTkLabel(ou_row, text=f" | Under %{pred['prob_under']*100:.1f}",
                         font=FONT_MAIN, text_color=self._COLOR_UNDER).pack(side="left")
            ctk.CTkLabel(ou_row, text=f"   ● {pred['ou_confidence']}",
                         font=FONT_MAIN, text_color=conf_col).pack(side="left")

            if pred.get("ou_h2h_note"):
                nc = SUBTEXT if "yok" in pred["ou_h2h_note"] else ACCENT2
                ctk.CTkLabel(card, text=f"  ℹ {pred['ou_h2h_note']}",
                             font=("Segoe UI", 10), text_color=nc, anchor="w",
                             ).grid(row=4, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 1))

            # 1X2 satırı
            if pred.get("result_verdict"):
                res_icon = {"EV SAHİBİ KAZANIR": "🏠", "BERABERE": "🟰",
                            "DEPLASMAN KAZANIR": "✈️"}.get(pred["result_verdict"], "")
                rc_col   = self._conf_color(pred.get("result_confidence", ""))
                res_row  = ctk.CTkFrame(card, fg_color="transparent")
                res_row.grid(row=5, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 1))
                ctk.CTkLabel(res_row, text=f"{res_icon} {pred['result_verdict']}",
                             font=FONT_MAIN, text_color=TEXT).pack(side="left")
                ctk.CTkLabel(res_row, text=f"  Ev %{pred['prob_home_win']*100:.1f}",
                             font=FONT_MAIN, text_color=self._COLOR_OVER).pack(side="left")
                ctk.CTkLabel(res_row, text=f" | Ber %{pred['prob_draw']*100:.1f}",
                             font=FONT_MAIN, text_color=SUBTEXT).pack(side="left")
                ctk.CTkLabel(res_row, text=f" | Dep %{pred['prob_away_win']*100:.1f}",
                             font=FONT_MAIN, text_color=self._COLOR_UNDER).pack(side="left")
                ctk.CTkLabel(res_row, text=f"   ● {pred['result_confidence']}",
                             font=FONT_MAIN, text_color=rc_col).pack(side="left")
                if pred.get("h2h_note"):
                    nc2 = SUBTEXT if "yok" in pred["h2h_note"] else ACCENT2
                    ctk.CTkLabel(card, text=f"  ℹ {pred['h2h_note']}",
                                 font=("Segoe UI", 10), text_color=nc2, anchor="w",
                                 ).grid(row=6, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 4))

            # Geçmiş maçlar + Kaydet butonları
            btn_col = ctk.CTkFrame(card, fg_color="transparent")
            btn_col.grid(row=0, column=1, rowspan=7, padx=8, pady=6, sticky="ne")
            h2h_btn = ctk.CTkButton(
                btn_col, text="📊 Geçmiş",
                font=("Segoe UI", 10),
                fg_color=BG_CARD, hover_color=ACCENT,
                text_color=TEXT, corner_radius=6, height=26, width=80,
                command=lambda h=pred["home"], a=pred["away"]: self._fb_show_h2h_popup(h, a),
            )
            h2h_btn.pack(side="top", pady=(0, 4))
            already  = pred["id"] in existing_ids
            save_btn = ctk.CTkButton(
                btn_col,
                text="✅ Kaydedildi" if already else "💾 Kaydet",
                font=("Segoe UI", 10),
                fg_color=ACCENT2 if already else BG_CARD,
                hover_color="#2ebd6b" if not already else ACCENT2,
                text_color="#000000" if already else TEXT,
                corner_radius=6, height=26, width=100,
                command=lambda p=pred, b=None: None,
            )
            save_btn.pack(side="top")

            def _make_save2(p, btn):
                def _save():
                    if p["id"] in {x["id"] for x in self._saved_predictions}:
                        return
                    self._saved_predictions.append(p)
                    self._fb_persist_saved_predictions()
                    self._fb_refresh_saved_tab()
                    btn.configure(text="✅ Kaydedildi",
                                  fg_color=ACCENT2, text_color="#000000",
                                  hover_color=ACCENT2)
                return _save

            save_btn.configure(command=_make_save2(pred, save_btn))

    # ── Manuel Tahmin Sekmesi ─────────────────────────────────────────────────

    def _build_fb_manual_tab(self):
        p = ctk.CTkFrame(self._fb_content, fg_color=BG_DARK, corner_radius=0)
        p.grid_columnconfigure(0, weight=1)
        p.grid_rowconfigure(3, weight=1)
        self._fb_panels["manual"] = p

        ctk.CTkLabel(p, text="Manuel Tahmin", font=FONT_BIG, text_color=TEXT
                     ).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 12))

        # Takım seçiciler
        sel = ctk.CTkFrame(p, fg_color=BG_CARD, corner_radius=12)
        sel.grid(row=1, column=0, columnspan=4, sticky="ew", ipady=10, pady=(0, 12))
        sel.grid_columnconfigure(1, weight=1)
        sel.grid_columnconfigure(3, weight=1)

        ctk.CTkLabel(sel, text="Ev Sahibi:", font=FONT_BOLD, text_color=TEXT
                     ).grid(row=0, column=0, padx=(16, 8), pady=8, sticky="w")
        self._fb_home_var = ctk.StringVar(value="— Önce CSV yükleyin —")
        self._fb_home_menu = ctk.CTkComboBox(
            sel, variable=self._fb_home_var,
            values=["— Önce CSV yükleyin —"],
            font=FONT_MAIN, fg_color=BG_MID, button_color=ACCENT,
            dropdown_fg_color=BG_MID, text_color=TEXT,
            height=36, state="normal",
            command=lambda v: self._fb_combobox_select(v, "home"),
        )
        self._fb_home_menu.grid(row=0, column=1, padx=(0, 16), pady=8, sticky="ew")
        self._fb_home_menu.bind("<KeyRelease>",
                                lambda e: self._fb_filter_teams(e, "home"))

        ctk.CTkLabel(sel, text="Deplasman:", font=FONT_BOLD, text_color=TEXT
                     ).grid(row=0, column=2, padx=(16, 8), pady=8, sticky="w")
        self._fb_away_var = ctk.StringVar(value="— Önce CSV yükleyin —")
        self._fb_away_menu = ctk.CTkComboBox(
            sel, variable=self._fb_away_var,
            values=["— Önce CSV yükleyin —"],
            font=FONT_MAIN, fg_color=BG_MID, button_color=ACCENT,
            dropdown_fg_color=BG_MID, text_color=TEXT,
            height=36, state="normal",
            command=lambda v: self._fb_combobox_select(v, "away"),
        )
        self._fb_away_menu.grid(row=0, column=3, padx=(0, 16), pady=8, sticky="ew")
        self._fb_away_menu.bind("<KeyRelease>",
                                lambda e: self._fb_filter_teams(e, "away"))
        self._fb_all_team_labels: list[str] = []   # "Liga · Takım" formatı

        btn_row2 = ctk.CTkFrame(p, fg_color="transparent")
        btn_row2.grid(row=2, column=0, columnspan=4, sticky="w", pady=(0, 12))

        ctk.CTkButton(
            btn_row2, text="🎯  Tahmin Et",
            font=FONT_BOLD, fg_color=ACCENT2, hover_color="#2ebd6b",
            text_color="#000000", corner_radius=10, height=44, width=160,
            command=self._fb_manual_predict,
        ).pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            btn_row2, text="📊  H2H İstatistikleri",
            font=FONT_MAIN, fg_color=BG_CARD, hover_color=BG_MID,
            text_color=TEXT, corner_radius=10, height=44, width=200,
            command=self._fb_show_stats,
        ).pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            btn_row2, text="💾  Tahmin Kaydet",
            font=FONT_MAIN, fg_color=BG_CARD, hover_color=BG_MID,
            text_color=TEXT, corner_radius=10, height=44, width=170,
            command=self._fb_save_manual_prediction,
        ).pack(side="left")

        self._fb_manual_output = ctk.CTkTextbox(
            p, font=FONT_CODE, fg_color=BG_CARD,
            text_color=TEXT, corner_radius=12,
            wrap="word", state="disabled"
        )
        self._fb_manual_output.grid(row=3, column=0, columnspan=4, sticky="nsew")
        self._fb_last_manual_pred: dict | None = None   # son tahmin (kaydetme için)

    def _fb_update_team_menus(self, teams: list):
        """CSV yüklenince takım listesini dropdown'lara doldur."""
        if self.svc and self.svc.stats:
            items = self.svc.stats.get_teams_by_league()  # [(league, team), ...]
            labels = [f"{lg}  ·  {tm}" for lg, tm in items]
        else:
            items  = [("", t) for t in sorted(teams)]
            labels = [t for t in sorted(teams)]
        self._fb_all_team_labels = labels
        self._fb_home_menu.configure(values=labels)
        self._fb_away_menu.configure(values=labels)
        if items:
            self._fb_home_var.set(items[0][1])
            self._fb_away_var.set(items[1][1] if len(items) > 1 else items[0][1])

    def _fb_get_team(self, var: ctk.StringVar) -> str:
        """ComboBox değerinden sadece takım adını döndür ("Liga · Takım" → "Takım")."""
        val = var.get().strip()
        if "  ·  " in val:
            return val.split("  ·  ", 1)[1].strip()
        return val

    def _fb_filter_teams(self, event, side: str):
        """Kullanıcı yazarken dropdown listesini filtrele."""
        var  = self._fb_home_var if side == "home" else self._fb_away_var
        menu = self._fb_home_menu if side == "home" else self._fb_away_menu
        q = var.get().strip().lower()
        if not q:
            menu.configure(values=self._fb_all_team_labels)
        else:
            filtered = [v for v in self._fb_all_team_labels if q in v.lower()]
            menu.configure(values=filtered if filtered else ["Eşleşme yok"])

    def _fb_combobox_select(self, value: str, side: str):
        """Dropdown'dan seçim yapılınca takım adını temizle (liga önekini çıkar)."""
        if "  ·  " in value:
            team = value.split("  ·  ", 1)[1].strip()
            var  = self._fb_home_var if side == "home" else self._fb_away_var
            var.set(team)

    def _fb_manual_predict(self):
        if not self.svc or not self.svc.predictor:
            messagebox.showwarning("Uyarı", "Önce CSV verisini yükleyin.")
            return
        home = self._fb_get_team(self._fb_home_var)
        away = self._fb_get_team(self._fb_away_var)
        if home == away:
            messagebox.showwarning("Uyarı", "Ev sahibi ve deplasman aynı olamaz.")
            return

        pred = self.svc.predictor.predict(home, away)
        if not pred:
            self._fb_set_manual(f"'{home}' veya '{away}' için yeterli veri yok.")
            self._fb_last_manual_pred = None
            return

        # H2H istatistiklerini de ekle
        h2h_text = self.svc.stats.h2h_summary(home, away)
        self._fb_set_manual(pred.summary() + "\n\n" + h2h_text)

        # Kaydetmek için sakla
        import datetime
        rp = pred.result_pred
        self._fb_last_manual_pred = {
            "id": f"{home}_vs_{away}_{datetime.datetime.now().strftime('%Y%m%d%H%M%S')}",
            "saved_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "match_date": "Manuel",
            "league": "",
            "home": home,
            "away": away,
            "ou_verdict":    pred.verdict,
            "ou_confidence": pred.confidence,
            "ou_h2h_note":   pred.ou_h2h_note,
            "prob_over":     round(pred.prob_over25, 4),
            "prob_under":    round(pred.prob_under25, 4),
            "expected_total": round(pred.expected_total, 2),
            "result_verdict":    rp.verdict    if rp else "",
            "result_confidence": rp.confidence if rp else "",
            "h2h_note":          rp.h2h_note   if rp else "",
            "prob_home_win": round(rp.prob_home_win, 4) if rp else 0,
            "prob_draw":     round(rp.prob_draw, 4)     if rp else 0,
            "prob_away_win": round(rp.prob_away_win, 4) if rp else 0,
            "ou_result":    None,
            "match_result": None,
        }

    def _fb_save_manual_prediction(self):
        if not self._fb_last_manual_pred:
            messagebox.showwarning("Uyarı", "Önce tahmin yapın.")
            return
        # Aynı ID tekrar eklenmesin
        existing_ids = {p["id"] for p in self._saved_predictions}
        if self._fb_last_manual_pred["id"] in existing_ids:
            messagebox.showinfo("Bilgi", "Bu tahmin zaten kaydedildi.")
            return
        self._saved_predictions.append(self._fb_last_manual_pred)
        self._fb_persist_saved_predictions()
        self._fb_refresh_saved_tab()
        messagebox.showinfo("Kaydedildi", "Tahmin başarıyla kaydedildi.")

    def _fb_save_auto_predictions(self):
        all_preds = self._fb_auto_predictions + self._fb_auto_predictions2
        if not all_preds:
            messagebox.showwarning("Uyarı", "Önce tahminleri çekin.")
            return
        existing_ids = {p["id"] for p in self._saved_predictions}
        new_count = 0
        for p in all_preds:
            if p["id"] not in existing_ids:
                self._saved_predictions.append(p)
                new_count += 1
        self._fb_persist_saved_predictions()
        self._fb_refresh_saved_tab()
        self._fb_render_auto_cards(self._fb_auto_predictions)
        self._fb_render_auto_cards2(self._fb_auto_predictions2)
        messagebox.showinfo("Kaydedildi", f"{new_count} yeni tahmin kaydedildi.")

    def _fb_show_stats(self):
        if not self.svc or not self.svc.stats:
            messagebox.showwarning("Uyarı", "Önce CSV verisini yükleyin.")
            return
        home = self._fb_get_team(self._fb_home_var)
        away = self._fb_get_team(self._fb_away_var)
        lines = [
            self.svc.stats.team_summary(home),
            "",
            self.svc.stats.team_summary(away),
            "",
            self.svc.stats.h2h_summary(home, away),
        ]
        self._fb_set_manual("\n".join(lines))

    def _fb_set_manual(self, text: str):
        self._fb_manual_output.configure(state="normal")
        self._fb_manual_output.delete("1.0", "end")
        self._fb_manual_output.insert("1.0", text)
        self._fb_manual_output.configure(state="disabled")

    # ── Kaydedilenler Sekmesi ─────────────────────────────────────────────────

    def _build_fb_saved_tab(self):
        p = ctk.CTkFrame(self._fb_content, fg_color=BG_DARK, corner_radius=0)
        p.grid_columnconfigure(0, weight=1)
        p.grid_rowconfigure(2, weight=1)
        self._fb_panels["saved"] = p

        # Üst: özet istatistik çubuğu
        self._fb_saved_stats_lbl = ctk.CTkLabel(
            p, text="💾 Kaydedilen Tahmin: 0  |  ✅ Tuttu: 0  |  ❌ Tutmadı: 0  |  📊 Tutma Oranı: —",
            font=FONT_BOLD, text_color=ACCENT2, anchor="w"
        )
        self._fb_saved_stats_lbl.grid(row=0, column=0, sticky="ew", padx=4, pady=(4, 8))

        # Temizle butonu
        ctk.CTkButton(
            p, text="🗑  Tüm Kayıtları Sil",
            font=FONT_MAIN, fg_color=DANGER, hover_color="#b02020",
            text_color="white", corner_radius=8, height=32, width=180,
            command=self._fb_clear_saved_predictions,
        ).grid(row=1, column=0, sticky="w", padx=4, pady=(0, 8))

        # Scrollable liste
        self._fb_saved_scroll = ctk.CTkScrollableFrame(
            p, fg_color=BG_CARD, corner_radius=12
        )
        self._fb_saved_scroll.grid(row=2, column=0, sticky="nsew")
        self._fb_saved_scroll.grid_columnconfigure(0, weight=1)

    def _fb_refresh_saved_tab(self):
        """Kaydedilen tahminler listesini yenile."""
        # Eski widget'ları temizle
        for w in self._fb_saved_scroll.winfo_children():
            w.destroy()

        preds = self._saved_predictions
        total  = len(preds)
        tuttu  = sum(1 for p in preds if p.get("ou_result") is True  or p.get("match_result") is True)
        tutmadi = sum(1 for p in preds if p.get("ou_result") is False or p.get("match_result") is False)
        # Gerçek oran: sadece işaretlenmiş olanlar
        checked_ou = [p for p in preds if p.get("ou_result") is not None]
        checked_mr = [p for p in preds if p.get("match_result") is not None]

        ou_correct  = sum(1 for p in checked_ou if p["ou_result"] is True)
        mr_correct  = sum(1 for p in checked_mr if p["match_result"] is True)

        ou_rate = f"%{ou_correct/len(checked_ou)*100:.1f}" if checked_ou else "—"
        mr_rate = f"%{mr_correct/len(checked_mr)*100:.1f}" if checked_mr else "—"

        self._fb_saved_stats_lbl.configure(
            text=(
                f"💾 Kayıt: {total}  |  "
                f"⚽ O/U tuttu: {ou_correct}/{len(checked_ou)} ({ou_rate})  |  "
                f"🏆 Sonuç tuttu: {mr_correct}/{len(checked_mr)} ({mr_rate})"
            )
        )

        if not preds:
            ctk.CTkLabel(
                self._fb_saved_scroll,
                text="Henüz kaydedilen tahmin yok.",
                font=FONT_MAIN, text_color=SUBTEXT
            ).grid(row=0, column=0, pady=20)
            return

        for idx, pred in enumerate(reversed(preds)):
            real_idx = total - 1 - idx
            self._fb_saved_card(real_idx, pred)

    def _fb_saved_card(self, idx: int, pred: dict):
        """Tek bir kaydedilen tahmin kartı."""
        card = ctk.CTkFrame(self._fb_saved_scroll, fg_color=BG_MID, corner_radius=10)
        card.grid(row=idx, column=0, sticky="ew", padx=6, pady=4, ipady=6)
        card.grid_columnconfigure(1, weight=1)

        def _on_saved_match_click(e, h=pred["home"], a=pred["away"]):
            self._fb_show_h2h_popup(h, a)

        # Sol: bilgi (tıklanabilir – H2H pop-up)
        info = ctk.CTkFrame(card, fg_color="transparent")
        info.grid(row=0, column=0, columnspan=2, sticky="ew", padx=10, pady=(6, 2))
        info.bind("<Button-1>", _on_saved_match_click)
        info.configure(cursor="hand2")

        date_lbl = f"[{pred.get('match_date','?')}]"
        league   = f"  {pred.get('league','')}" if pred.get("league") else ""
        saved_at = pred.get("saved_at", "")
        header   = f"{date_lbl}{league}   ·   Kaydedildi: {saved_at}"
        ctk.CTkLabel(info, text=header, font=("Segoe UI", 10), text_color=SUBTEXT
                     ).pack(anchor="w")

        ou_icon  = "🔴" if pred["ou_verdict"] == "OVER 2.5" else "🔵"
        res_icon = {"EV SAHİBİ KAZANIR": "🏠", "BERABERE": "🟰", "DEPLASMAN KAZANIR": "✈️"}.get(
            pred.get("result_verdict", ""), "")
        match_line = (
            f"  {pred['home']}  vs  {pred['away']}\n"
            f"  {ou_icon} O/U: {pred['ou_verdict']}  [{pred['ou_confidence']}]  "
            f"  Over %{pred['prob_over']*100:.1f} | Under %{pred['prob_under']*100:.1f}\n"
        )
        if pred.get("result_verdict"):
            match_line += (
                f"  {res_icon} Sonuç: {pred['result_verdict']}  [{pred.get('result_confidence','')}]  "
                f"  Ev %{pred.get('prob_home_win',0)*100:.1f} | Ber %{pred.get('prob_draw',0)*100:.1f} | Dep %{pred.get('prob_away_win',0)*100:.1f}"
            )

        lbl = ctk.CTkLabel(info, text=match_line, font=FONT_CODE, text_color=TEXT,
                     justify="left", anchor="w", cursor="hand2")
        lbl.pack(anchor="w")
        lbl.bind("<Button-1>", _on_saved_match_click)

        # Sağ: Geçmiş maçlar + işaretleme butonları
        btn_area = ctk.CTkFrame(card, fg_color="transparent")
        btn_area.grid(row=1, column=0, columnspan=2, sticky="ew", padx=10, pady=(2, 4))

        ctk.CTkButton(
            btn_area, text="📊 Geçmiş maçlar",
            font=("Segoe UI", 10),
            fg_color=BG_CARD, hover_color=ACCENT,
            text_color=TEXT, corner_radius=6, height=26, width=120,
            command=lambda h=pred["home"], a=pred["away"]: self._fb_show_h2h_popup(h, a),
        ).pack(side="left", padx=(0, 12))

        # O/U sonucu
        ctk.CTkLabel(btn_area, text="O/U:", font=FONT_MAIN, text_color=SUBTEXT, width=40
                     ).pack(side="left")
        ou_r = pred.get("ou_result")
        ctk.CTkButton(
            btn_area, text="✅ Tuttu" if ou_r is True else "Tuttu",
            font=("Segoe UI", 11),
            fg_color=ACCENT2 if ou_r is True else BG_CARD,
            hover_color="#2ebd6b", text_color="black" if ou_r is True else TEXT,
            corner_radius=6, height=28, width=80,
            command=lambda i=idx: self._fb_mark_pred(i, "ou_result", True),
        ).pack(side="left", padx=(4, 2))
        ctk.CTkButton(
            btn_area, text="❌ Tutmadı" if ou_r is False else "Tutmadı",
            font=("Segoe UI", 11),
            fg_color=DANGER if ou_r is False else BG_CARD,
            hover_color="#b02020", text_color="white" if ou_r is False else TEXT,
            corner_radius=6, height=28, width=90,
            command=lambda i=idx: self._fb_mark_pred(i, "ou_result", False),
        ).pack(side="left", padx=(0, 12))

        # Maç sonucu
        ctk.CTkLabel(btn_area, text="Sonuç:", font=FONT_MAIN, text_color=SUBTEXT, width=52
                     ).pack(side="left")
        mr_r = pred.get("match_result")
        ctk.CTkButton(
            btn_area, text="✅ Tuttu" if mr_r is True else "Tuttu",
            font=("Segoe UI", 11),
            fg_color=ACCENT2 if mr_r is True else BG_CARD,
            hover_color="#2ebd6b", text_color="black" if mr_r is True else TEXT,
            corner_radius=6, height=28, width=80,
            command=lambda i=idx: self._fb_mark_pred(i, "match_result", True),
        ).pack(side="left", padx=(4, 2))
        ctk.CTkButton(
            btn_area, text="❌ Tutmadı" if mr_r is False else "Tutmadı",
            font=("Segoe UI", 11),
            fg_color=DANGER if mr_r is False else BG_CARD,
            hover_color="#b02020", text_color="white" if mr_r is False else TEXT,
            corner_radius=6, height=28, width=90,
            command=lambda i=idx: self._fb_mark_pred(i, "match_result", False),
        ).pack(side="left", padx=(0, 12))

        # Sil butonu
        ctk.CTkButton(
            btn_area, text="🗑",
            font=FONT_MAIN, fg_color="transparent", hover_color=BG_DARK,
            text_color=SUBTEXT, corner_radius=6, height=28, width=32,
            command=lambda i=idx: self._fb_delete_saved(i),
        ).pack(side="right")

    def _fb_mark_pred(self, idx: int, field: str, value: bool):
        """Tahmin işaretle (tuttu/tutmadı), toggle destekli."""
        if idx >= len(self._saved_predictions):
            return
        current = self._saved_predictions[idx].get(field)
        # Aynı değere tekrar basınca iptal et
        self._saved_predictions[idx][field] = None if current == value else value
        self._fb_persist_saved_predictions()
        self._fb_refresh_saved_tab()

    def _fb_delete_saved(self, idx: int):
        if idx >= len(self._saved_predictions):
            return
        self._saved_predictions.pop(idx)
        self._fb_persist_saved_predictions()
        self._fb_refresh_saved_tab()

    def _fb_clear_saved_predictions(self):
        if not self._saved_predictions:
            return
        if messagebox.askyesno("Onayla", "Tüm kaydedilen tahminler silinsin mi?"):
            self._saved_predictions.clear()
            self._fb_persist_saved_predictions()
            self._fb_refresh_saved_tab()

    def _fb_persist_saved_predictions(self):
        """Kaydedilen tahminleri diske yaz."""
        from src.utils.config import Config
        Config.save_predictions(self._saved_predictions)

    def _fb_load_saved_predictions(self):
        """Uygulama açılışında kaydedilen tahminleri yükle."""
        from src.utils.config import Config
        self._saved_predictions = Config.load_saved_predictions()
        self._fb_refresh_saved_tab()

    # ── Status bar ─────────────────────────────────────────────────────────────

    def _build_statusbar(self):
        sb = ctk.CTkFrame(self, fg_color=BG_MID, height=28, corner_radius=0)
        sb.grid(row=2, column=0, sticky="ew")
        sb.grid_propagate(False)
        self._status_bar = ctk.CTkLabel(
            sb, text="Başlatılıyor…",
            font=("Segoe UI", 10), text_color=SUBTEXT, anchor="w"
        )
        self._status_bar.pack(side="left", padx=12)

    def _set_status(self, text: str):
        self._status_bar.configure(text=text)

    # ── Servis başlatma (arka plan) ────────────────────────────────────────────

    def _start_services(self):
        def _run():
            try:
                svc = Services()
                self._q.put(("ready", svc))
            except Exception as e:
                self._q.put(("error", str(e)))

        threading.Thread(target=_run, daemon=True).start()

    # ── Mesaj kuyruğu (UI güncellemeleri) ─────────────────────────────────────

    def _poll_queue(self):
        try:
            while True:
                msg, data = self._q.get_nowait()

                if msg == "ready":
                    self.svc = data
                    self._set_status("Hazır.")

                elif msg == "error":
                    self._set_status(f"Hata: {data}")

                elif msg == "fb_csv_done":
                    status_text, teams, new_entries = data
                    self._fb_log(status_text, clear=True)
                    if new_entries:
                        self._loaded_csv_files.extend(new_entries)
                    self._fb_refresh_loaded_tab()
                    self._fb_save_csv_list()   # ← kalıcı kaydet
                    if teams:
                        self._fb_update_team_menus(teams)
                        self._set_status(f"Futbol verisi hazır — {len(teams)} takım")

                elif msg == "fb_auto_msg":
                    self._fb_set_auto(data)

                elif msg == "fb_auto_preds":
                    self._fb_auto_predictions = data
                    self._fb_render_auto_cards(data)

                elif msg == "fb_auto_preds2":
                    self._fb_auto_predictions2 = data
                    if data:
                        self._fb_render_auto_cards2(data)
                    else:
                        self._fb_set_auto2(
                            "Model 2: maç bulunamadı veya CSV yüklenmedi.\n"
                            "Sağ üstten CSV yükleyip tekrar çekin."
                        )

                elif msg == "dc_fit_status":
                    # Ara ilerleme mesajı
                    self._dc_status_lbl.configure(text=data, text_color=SUBTEXT)
                    if hasattr(self, "_m2_status_lbl"):
                        self._m2_status_lbl.configure(text=data, text_color=SUBTEXT)

                elif msg == "dc_fit_done":
                    ok, source = data
                    if ok:
                        m = self.svc.dc_model
                        from_cache = source == "cache"
                        summary = (f"✅ Hazır — {m.n_matches:,} maç, "
                                   f"{m.n_teams} takım, {len(m.leagues)} lig")
                        cache_txt = ("⚡ Önbellekten yüklendi (hızlı)"
                                     if from_cache else "💾 Eğitildi ve önbelleğe kaydedildi")
                        self._dc_status_lbl.configure(text=summary, text_color=ACCENT2)
                        if hasattr(self, "_m2_status_lbl"):
                            self._m2_status_lbl.configure(text=summary, text_color=ACCENT2)
                            self._m2_cache_lbl.configure(text=cache_txt, text_color=ACCENT2)
                        self._set_status(
                            f"Model 2 hazır {'(önbellek)' if from_cache else ''} — "
                            f"{m.n_teams} takım"
                        )
                    else:
                        err = source
                        self._dc_status_lbl.configure(text=f"❌ {err}", text_color=DANGER)
                        if hasattr(self, "_m2_status_lbl"):
                            self._m2_status_lbl.configure(text=f"❌ {err}", text_color=DANGER)

        except queue.Empty:
            pass

        self.after(80, self._poll_queue)


# ── Giriş noktası ─────────────────────────────────────────────────────────────

def launch():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    launch()
