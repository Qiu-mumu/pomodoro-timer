import tkinter as tk
from tkinter import ttk, messagebox
import time
import json
import os
from datetime import date
import platform

# ── Configuration ──────────────────────────────────────────────────────────
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pomodoro_config.json")

DEFAULT_CONFIG = {
    "work_duration": 25 * 60,
    "short_break": 5 * 60,
    "long_break": 15 * 60,
    "sessions_before_long": 4,
    "always_on_top": False,
    "sound_enabled": True,
}

STATS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pomodoro_stats.json")

IDLE, WORK, BREAK = "idle", "work", "break"


class SoundPlayer:
    """Cross-platform sound notification."""

    @staticmethod
    def play():
        try:
            if platform.system() == "Windows":
                import winsound
                freq, dur = 880, 300
                for _ in range(3):
                    winsound.Beep(freq, dur)
                    time.sleep(0.08)
            elif platform.system() == "Darwin":
                os.system("afplay /System/Library/Sounds/Ping.aiff &")
            else:
                os.system('printf "\\a" &')
        except Exception:
            pass


class PomodoroTimer:
    def __init__(self):
        self.load_config()
        self.load_stats()

        self.root = tk.Tk()
        self.root.title("番茄钟 · Pomodoro")
        self.root.geometry("420x560")
        self.root.minsize(380, 500)

        # Center on screen
        self.center_window()

        # Color scheme
        self.colors = {
            "bg": "#1a1a2e",
            "fg": "#eaeaea",
            "accent": "#e94560",
            "accent2": "#0f3460",
            "accent3": "#16213e",
            "success": "#4ecca3",
            "warning": "#f5c518",
            "muted": "#8888aa",
        }
        self.root.configure(bg=self.colors["bg"])

        self.state = IDLE
        self.time_remaining = self.config["work_duration"]
        self.running = False
        self.timer_job = None
        self._break_total = None
        self._save_pending = None

        self.build_ui()
        self.apply_window_settings()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        # Keyboard shortcuts
        self.root.bind("<space>", lambda e: self.toggle_timer())
        self.root.bind("<r>", lambda e: self.reset_timer())
        self.root.bind("<Escape>", lambda e: self.root.attributes("-topmost", False))

    # ── Config / Stats ──────────────────────────────────────────────────

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r") as f:
                    self.config = {**DEFAULT_CONFIG, **json.load(f)}
            except Exception:
                self.config = DEFAULT_CONFIG.copy()
        else:
            self.config = DEFAULT_CONFIG.copy()

    def save_config(self):
        self._save_pending = None
        with open(CONFIG_FILE, "w") as f:
            json.dump(self.config, f, indent=2)

    def schedule_save_config(self):
        if self._save_pending:
            self.root.after_cancel(self._save_pending)
        self._save_pending = self.root.after(500, self.save_config)

    def load_stats(self):
        today = str(date.today())
        if os.path.exists(STATS_FILE):
            try:
                with open(STATS_FILE, "r") as f:
                    self.stats = json.load(f)
                if self.stats.get("date") != today:
                    self.stats = {"date": today, "today_sessions": 0, "total_sessions": self.stats.get("total_sessions", 0)}
            except Exception:
                self.stats = {"date": today, "today_sessions": 0, "total_sessions": 0}
        else:
            self.stats = {"date": today, "today_sessions": 0, "total_sessions": 0}

    def save_stats(self):
        with open(STATS_FILE, "w") as f:
            json.dump(self.stats, f, indent=2)

    def center_window(self):
        self.root.update_idletasks()
        w, h = 420, 560
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = (sw - w) // 2
        y = (sh - h) // 2
        self.root.geometry(f"{w}x{h}+{x}+{y}")

    def apply_window_settings(self):
        self.root.attributes("-topmost", self.config.get("always_on_top", False))

    # ── UI Construction ─────────────────────────────────────────────────

    def build_ui(self):
        # Container with padding
        container = tk.Frame(self.root, bg=self.colors["bg"])
        container.pack(fill="both", expand=True, padx=30, pady=25)

        # ── Header ──
        header = tk.Frame(container, bg=self.colors["bg"])
        header.pack(fill="x", pady=(0, 5))

        tk.Label(
            header,
            text="🍅 番茄钟",
            font=("Segoe UI", 18, "bold"),
            bg=self.colors["bg"],
            fg=self.colors["fg"],
        ).pack(side="left")

        # Settings button
        self.settings_btn = tk.Label(
            header,
            text="⚙",
            font=("Segoe UI", 16),
            bg=self.colors["bg"],
            fg=self.colors["muted"],
            cursor="hand2",
        )
        self.settings_btn.pack(side="right")
        self.settings_btn.bind("<Button-1>", lambda e: self.open_settings())
        self.settings_btn.bind("<Enter>", lambda e: self.settings_btn.configure(fg=self.colors["fg"]))
        self.settings_btn.bind("<Leave>", lambda e: self.settings_btn.configure(fg=self.colors["muted"]))

        # ── Session indicator ──
        self.session_label = tk.Label(
            container,
            text=self.get_session_text(),
            font=("Segoe UI", 10),
            bg=self.colors["bg"],
            fg=self.colors["muted"],
        )
        self.session_label.pack(pady=(0, 5))

        # ── Phase indicator ──
        self.phase_label = tk.Label(
            container,
            text="准备开始",
            font=("Segoe UI", 12),
            bg=self.colors["bg"],
            fg=self.colors["accent"],
        )
        self.phase_label.pack(pady=(0, 15))

        # ── Circular progress ──
        self.canvas = tk.Canvas(
            container,
            width=260,
            height=260,
            bg=self.colors["bg"],
            highlightthickness=0,
        )
        self.canvas.pack(pady=(0, 10))

        # Canvas items
        self.progress_bg = self.canvas.create_oval(15, 15, 245, 245, outline=self.colors["accent3"], width=8)
        self.progress_arc = self.canvas.create_arc(
            15, 15, 245, 245,
            start=90, extent=0,
            outline=self.colors["accent"],
            width=8,
            style="arc",
        )
        self.time_text = self.canvas.create_text(
            130, 110,
            text="25:00",
            font=("Segoe UI", 44, "bold"),
            fill=self.colors["fg"],
            anchor="center",
        )
        self.status_text = self.canvas.create_text(
            130, 150,
            text="点击开始",
            font=("Segoe UI", 11),
            fill=self.colors["muted"],
            anchor="center",
        )

        # ── Controls ──
        controls = tk.Frame(container, bg=self.colors["bg"])
        controls.pack(pady=(5, 10))

        self.start_btn = self.create_button(controls, "▶ 开始", self.colors["success"], self.toggle_timer)
        self.start_btn.pack(side="left", padx=5)

        self.reset_btn = self.create_button(controls, "↺ 重置", self.colors["muted"], self.reset_timer)
        self.reset_btn.pack(side="left", padx=5)

        # ── Stats row ──
        stats_frame = tk.Frame(container, bg=self.colors["bg"])
        stats_frame.pack(fill="x", pady=(5, 0))

        self.stats_label = tk.Label(
            stats_frame,
            text=self.get_stats_text(),
            font=("Segoe UI", 10),
            bg=self.colors["bg"],
            fg=self.colors["muted"],
        )
        self.stats_label.pack()

    def create_button(self, parent, text, color, command):
        btn = tk.Label(
            parent,
            text=text,
            font=("Segoe UI", 12, "bold"),
            bg=color,
            fg="#ffffff",
            padx=18,
            pady=8,
            cursor="hand2",
        )
        btn.configure(relief="flat")
        btn.bind("<Button-1>", lambda e: command())
        btn.bind("<Enter>", lambda e: btn.configure(bg=self.lighten(color)))
        btn.bind("<Leave>", lambda e: btn.configure(bg=color))

        # Round corners effect via padding
        return btn

    def lighten(self, hex_color, factor=0.2):
        hex_color = hex_color.lstrip("#")
        r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
        r = min(255, int(r + (255 - r) * factor))
        g = min(255, int(g + (255 - g) * factor))
        b = min(255, int(b + (255 - b) * factor))
        return f"#{r:02x}{g:02x}{b:02x}"

    # ── Timer Logic ─────────────────────────────────────────────────────

    def toggle_timer(self):
        if self.state == IDLE:
            self.start_work()
        elif self.running:
            self.pause_timer()
        else:
            self.resume_timer()

    def start_work(self):
        self.state = WORK
        self.time_remaining = self.config["work_duration"]
        self.running = True
        self.update_ui_state()
        self.start_btn.configure(text="⏸ 暂停")
        self.phase_label.configure(text="🎯 专注时间", fg=self.colors["accent"])
        self.update_clock()

    def start_break(self, is_long=False):
        self.state = BREAK
        self.time_remaining = self.config["long_break"] if is_long else self.config["short_break"]
        self._break_total = self.time_remaining
        self.running = True
        self.update_ui_state()
        self.start_btn.configure(text="⏸ 暂停")
        label = "☕ 长休息 — 放松一下" if is_long else "☕ 短休息 — 休息一下"
        self.phase_label.configure(text=label, fg=self.colors["success"])
        self.update_clock()

    def pause_timer(self):
        self.running = False
        if self.timer_job:
            self.root.after_cancel(self.timer_job)
            self.timer_job = None
        self.start_btn.configure(text="▶ 继续")
        self.canvas.itemconfig(self.status_text, text="已暂停")

    def resume_timer(self):
        self.running = True
        self.start_btn.configure(text="⏸ 暂停")
        self.canvas.itemconfig(self.status_text, text="专注中..." if self.state == WORK else "休息中")
        self.update_clock()

    def reset_timer(self):
        if self.timer_job:
            self.root.after_cancel(self.timer_job)
            self.timer_job = None
        self.running = False
        self.state = IDLE
        self.time_remaining = self.config["work_duration"]
        self.start_btn.configure(text="▶ 开始")
        self.phase_label.configure(text="准备开始", fg=self.colors["accent"])
        self.canvas.itemconfig(self.status_text, text="点击开始")
        self.update_display()
        self.canvas.itemconfig(self.progress_arc, extent=0)

    def update_clock(self):
        if not self.running:
            return
        if self.time_remaining <= 0:
            self.on_timer_complete()
            return

        self.update_display()
        self.timer_job = self.root.after(1000, self.tick)

    def tick(self):
        self.time_remaining -= 1
        self.update_clock()

    def on_timer_complete(self):
        self.running = False
        self.timer_job = None

        if self.config.get("sound_enabled", True):
            SoundPlayer.play()

        if self.state == WORK:
            self.stats["today_sessions"] += 1
            self.stats["total_sessions"] = self.stats.get("total_sessions", 0) + 1
            self.save_stats()

            is_long = self.stats["today_sessions"] % self.config["sessions_before_long"] == 0
            duration_min = self.config["long_break"] // 60 if is_long else self.config["short_break"] // 60
            sessions = self.stats["today_sessions"]
            msg = f"第 {sessions} 个番茄完成！\n休息 {duration_min} 分钟吧 👏"
            messagebox.showinfo("番茄完成!", msg)

            self.canvas.itemconfig(self.status_text, text="休息中")
            self.start_btn.configure(text="▶ 开始")
            self.start_break(is_long)
        else:
            # Break is over
            messagebox.showinfo("休息结束", "休息结束，开始下一个番茄吧！")
            self.reset_timer()

    def update_display(self):
        mins, secs = divmod(self.time_remaining, 60)
        display = f"{mins:02d}:{secs:02d}"
        self.canvas.itemconfig(self.time_text, text=display)

        if self.state == WORK:
            total = self.config["work_duration"]
        elif self.state == BREAK:
            total = self._break_total
        else:
            total = self.config["work_duration"]

        progress = 1 - (self.time_remaining / total) if total > 0 else 1
        extent = progress * 360
        self.canvas.itemconfig(self.progress_arc, extent=extent)

    def update_ui_state(self):
        self.session_label.configure(text=self.get_session_text())
        self.stats_label.configure(text=self.get_stats_text())

    def get_session_text(self):
        s = self.stats["today_sessions"]
        if s == 0:
            return "今日尚未开始"
        n = self.config["sessions_before_long"]
        pos = s % n
        return f"今日 • 第 {s} 个番茄  |  还有 {n - pos if pos != 0 else n} 个到长休息"

    def get_stats_text(self):
        s = self.stats["today_sessions"]
        total = self.stats.get("total_sessions", 0)
        return f"今日完成: {s}   |   总计: {total}"

    # ── Settings Window ─────────────────────────────────────────────────

    def open_settings(self):
        win = tk.Toplevel(self.root)
        win.title("设置")
        win.geometry("380x420")
        win.configure(bg=self.colors["bg"])
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()

        # Center on parent
        x = self.root.winfo_x() + (self.root.winfo_width() - 380) // 2
        y = self.root.winfo_y() + (self.root.winfo_height() - 420) // 2
        win.geometry(f"+{x}+{y}")

        tk.Label(
            win, text="设置",
            font=("Segoe UI", 16, "bold"),
            bg=self.colors["bg"],
            fg=self.colors["fg"],
        ).pack(pady=(20, 15))

        form = tk.Frame(win, bg=self.colors["bg"])
        form.pack(padx=30, fill="x")

        def add_slider(label, key, min_val, max_val, step=1, default_minutes=25):
            rf = tk.Frame(form, bg=self.colors["bg"])
            rf.pack(fill="x", pady=6)

            tk.Label(
                rf, text=label,
                font=("Segoe UI", 10),
                bg=self.colors["bg"],
                fg=self.colors["fg"],
                anchor="w",
            ).pack(fill="x")

            val_frame = tk.Frame(rf, bg=self.colors["bg"])
            val_frame.pack(fill="x")

            current_val = self.config.get(key, default_minutes * 60) // 60

            var = tk.StringVar(value=str(current_val))

            val_label = tk.Label(
                val_frame, text=f"{current_val} 分钟",
                font=("Segoe UI", 14, "bold"),
                bg=self.colors["bg"],
                fg=self.colors["accent"],
            )
            val_label.pack(side="right")

            def on_slider_change(v):
                val = int(float(v))
                var.set(str(val))
                val_label.configure(text=f"{val} 分钟")
                self.config[key] = val * 60
                if self.state == IDLE:
                    self.time_remaining = self.config["work_duration"]
                    self.update_display()
                self.schedule_save_config()

            slider = ttk.Scale(
                val_frame,
                from_=min_val,
                to=max_val,
                value=current_val,
                orient="horizontal",
                command=on_slider_change,
            )
            slider.pack(side="left", fill="x", expand=True, padx=(0, 10))

            return slider

        add_slider("🍅 专注时长", "work_duration", 15, 60, default_minutes=25)
        add_slider("☕ 短休息", "short_break", 1, 15, default_minutes=5)
        add_slider("🌙 长休息", "long_break", 5, 30, default_minutes=15)

        # Sessions before long break
        rf = tk.Frame(form, bg=self.colors["bg"])
        rf.pack(fill="x", pady=6)
        tk.Label(
            rf, text="🔄 长休息间隔 (番茄数)",
            font=("Segoe UI", 10),
            bg=self.colors["bg"],
            fg=self.colors["fg"],
            anchor="w",
        ).pack(fill="x")

        val_frame = tk.Frame(rf, bg=self.colors["bg"])
        val_frame.pack(fill="x")

        session_var = tk.StringVar(value=str(self.config["sessions_before_long"]))

        session_val = tk.Label(
            val_frame, text=f"{self.config['sessions_before_long']} 个",
            font=("Segoe UI", 14, "bold"),
            bg=self.colors["bg"],
            fg=self.colors["accent"],
        )
        session_val.pack(side="right")

        def on_session_change(v):
            val = int(float(v))
            session_var.set(str(val))
            session_val.configure(text=f"{val} 个")
            self.config["sessions_before_long"] = val
            self.session_label.configure(text=self.get_session_text())
            self.schedule_save_config()

        ttk.Scale(
            val_frame,
            from_=2,
            to=8,
            value=self.config["sessions_before_long"],
            orient="horizontal",
            command=on_session_change,
        ).pack(side="left", fill="x", expand=True, padx=(0, 10))

        # Toggle options
        toggles_frame = tk.Frame(form, bg=self.colors["bg"])
        toggles_frame.pack(fill="x", pady=(15, 0))

        # Always on top
        top_frame = tk.Frame(toggles_frame, bg=self.colors["bg"])
        top_frame.pack(fill="x", pady=4)
        self.top_var = tk.BooleanVar(value=self.config.get("always_on_top", False))
        tk.Checkbutton(
            top_frame,
            text="窗口置顶",
            variable=self.top_var,
            bg=self.colors["bg"],
            fg=self.colors["fg"],
            selectcolor=self.colors["accent3"],
            activebackground=self.colors["bg"],
            activeforeground=self.colors["fg"],
            font=("Segoe UI", 10),
            command=self.toggle_always_on_top,
        ).pack(side="left")

        # Sound
        sound_frame = tk.Frame(toggles_frame, bg=self.colors["bg"])
        sound_frame.pack(fill="x", pady=4)
        self.sound_var = tk.BooleanVar(value=self.config.get("sound_enabled", True))
        tk.Checkbutton(
            sound_frame,
            text="声音提示",
            variable=self.sound_var,
            bg=self.colors["bg"],
            fg=self.colors["fg"],
            selectcolor=self.colors["accent3"],
            activebackground=self.colors["bg"],
            activeforeground=self.colors["fg"],
            font=("Segoe UI", 10),
            command=self.toggle_sound,
        ).pack(side="left")

        # Reset stats button
        tk.Button(
            win,
            text="重置统计数据",
            command=self.reset_stats,
            bg=self.colors["accent3"],
            fg=self.colors["fg"],
            relief="flat",
            font=("Segoe UI", 10),
            padx=15,
            pady=5,
            cursor="hand2",
        ).pack(pady=(20, 0))

    def toggle_always_on_top(self):
        self.config["always_on_top"] = self.top_var.get()
        self.root.attributes("-topmost", self.config["always_on_top"])
        self.schedule_save_config()

    def toggle_sound(self):
        self.config["sound_enabled"] = self.sound_var.get()
        self.schedule_save_config()

    def reset_stats(self):
        if messagebox.askyesno("确认", "确定要重置所有统计数据吗？"):
            self.stats = {"date": str(date.today()), "today_sessions": 0, "total_sessions": 0}
            self.save_stats()
            self.session_label.configure(text=self.get_session_text())
            self.stats_label.configure(text=self.get_stats_text())
            messagebox.showinfo("完成", "统计数据已重置")

    # ── Window Events ───────────────────────────────────────────────────

    def on_close(self):
        if self.running:
            if not messagebox.askyesno("确认退出", "定时器正在运行，确定要退出吗？"):
                return
        if self.timer_job:
            self.root.after_cancel(self.timer_job)
        self.save_config()
        self.save_stats()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    app = PomodoroTimer()
    app.run()
