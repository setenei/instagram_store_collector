from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import traceback
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .config import (
    APP_NAME,
    BROWSER_PROFILE_DIR,
    DEFAULT_BATCH_SIZE,
    DEFAULT_DELAY_MAX,
    DEFAULT_DELAY_MIN,
    DEFAULT_START_ROW,
    DEFAULT_EXCEL_PATH,
    MAX_BATCH_SIZE,
    MIN_BATCH_SIZE,
    MIN_START_ROW,
    STATE_DB_PATH,
)
from .excel_store import ExcelStore, ExcelStoreError
from .instagram_client import InstagramChallenge, InstagramClient, InstagramError
from .state_store import StateStore


class CollectorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("900x690")
        self.root.minsize(820, 620)

        self.messages: queue.Queue[tuple[str, object]] = queue.Queue()
        self.stop_event = threading.Event()
        self.worker: threading.Thread | None = None

        self.instagram_username = tk.StringVar()
        self.excel_path = tk.StringVar(value=str(DEFAULT_EXCEL_PATH))
        self.start_row = tk.IntVar(value=DEFAULT_START_ROW)
        self.batch_size = tk.IntVar(value=DEFAULT_BATCH_SIZE)
        self.delay_min = tk.DoubleVar(value=DEFAULT_DELAY_MIN)
        self.delay_max = tk.DoubleVar(value=DEFAULT_DELAY_MAX)
        self.status = tk.StringVar(value="Ready")
        self.progress_value = tk.DoubleVar(value=0)

        self._build_ui()
        self.root.after(150, self._process_messages)

    def _build_ui(self) -> None:
        outer = ttk.Frame(self.root, padding=16)
        outer.pack(fill="both", expand=True)

        title = ttk.Label(outer, text=APP_NAME, font=("Segoe UI", 18, "bold"))
        title.pack(anchor="w")
        ttk.Label(
            outer,
            text="Reads the dedicated account's Following list and updates the 16-column Excel database.",
        ).pack(anchor="w", pady=(2, 14))

        settings = ttk.LabelFrame(outer, text="Settings", padding=12)
        settings.pack(fill="x")
        settings.columnconfigure(1, weight=1)

        ttk.Label(settings, text="Dedicated Instagram username").grid(row=0, column=0, sticky="w", padx=(0, 10), pady=4)
        ttk.Entry(settings, textvariable=self.instagram_username).grid(row=0, column=1, sticky="ew", pady=4)

        ttk.Label(settings, text="Excel database").grid(row=1, column=0, sticky="w", padx=(0, 10), pady=4)
        ttk.Entry(settings, textvariable=self.excel_path).grid(row=1, column=1, sticky="ew", pady=4)
        ttk.Button(settings, text="Browse", command=self._browse_excel).grid(row=1, column=2, padx=(8, 0), pady=4)

        controls = ttk.Frame(settings)
        controls.grid(row=2, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Label(controls, text="Starting Excel row").pack(side="left")
        ttk.Spinbox(controls, from_=MIN_START_ROW, to=1_000_000, width=8, textvariable=self.start_row).pack(side="left", padx=(6, 16))
        ttk.Label(controls, text="Batch size").pack(side="left")
        ttk.Spinbox(controls, from_=MIN_BATCH_SIZE, to=MAX_BATCH_SIZE, width=6, textvariable=self.batch_size).pack(side="left", padx=(6, 16))
        ttk.Label(controls, text="Delay (seconds)").pack(side="left")
        ttk.Spinbox(controls, from_=2, to=60, increment=0.5, width=6, textvariable=self.delay_min).pack(side="left", padx=(6, 4))
        ttk.Label(controls, text="to").pack(side="left")
        ttk.Spinbox(controls, from_=2, to=90, increment=0.5, width=6, textvariable=self.delay_max).pack(side="left", padx=(4, 0))

        actions = ttk.LabelFrame(outer, text="Actions", padding=12)
        actions.pack(fill="x", pady=(12, 0))
        for column in range(3):
            actions.columnconfigure(column, weight=1)

        self.action_buttons: list[ttk.Button] = []
        specs = [
            ("Open Instagram / Login", self.open_login, 0, 0),
            ("Scan Following List", self.scan_following, 0, 1),
            ("Add New Accounts", self.add_new_accounts, 0, 2),
            ("Update Existing Statistics", self.update_existing, 1, 0),
            ("Collect Joined Years", self.collect_joined_years, 1, 1),
            ("Open Excel Database", self.open_excel, 1, 2),
        ]
        for text, command, row, column in specs:
            button = ttk.Button(actions, text=text, command=command)
            button.grid(row=row, column=column, sticky="ew", padx=5, pady=5)
            if command is not self.open_excel:
                self.action_buttons.append(button)

        stop = ttk.Button(actions, text="Stop Current Run", command=self.stop_current)
        stop.grid(row=2, column=0, columnspan=3, sticky="ew", padx=5, pady=(10, 5))

        progress_frame = ttk.Frame(outer)
        progress_frame.pack(fill="x", pady=(14, 8))
        ttk.Label(progress_frame, textvariable=self.status).pack(anchor="w")
        ttk.Progressbar(progress_frame, variable=self.progress_value, maximum=100).pack(fill="x", pady=(5, 0))

        log_frame = ttk.LabelFrame(outer, text="Activity log", padding=8)
        log_frame.pack(fill="both", expand=True)
        self.log_text = tk.Text(log_frame, height=18, wrap="word", state="disabled", font=("Consolas", 10))
        scrollbar = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scrollbar.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def _browse_excel(self) -> None:
        selected = filedialog.askopenfilename(filetypes=[("Excel workbooks", "*.xlsx")])
        if selected:
            self.excel_path.set(selected)

    def log(self, message: str) -> None:
        self.messages.put(("log", message))

    def set_progress(self, current: int, total: int, message: str) -> None:
        percent = 0 if total <= 0 else (current / total) * 100
        self.messages.put(("progress", (percent, message)))

    def _process_messages(self) -> None:
        try:
            while True:
                kind, payload = self.messages.get_nowait()
                if kind == "log":
                    self.log_text.configure(state="normal")
                    self.log_text.insert("end", str(payload) + "\n")
                    self.log_text.see("end")
                    self.log_text.configure(state="disabled")
                elif kind == "progress":
                    percent, message = payload
                    self.progress_value.set(float(percent))
                    self.status.set(str(message))
                elif kind == "done":
                    self._set_busy(False)
                    self.status.set(str(payload))
                elif kind == "error":
                    self._set_busy(False)
                    self.status.set("Stopped with an error")
                    messagebox.showerror(APP_NAME, str(payload))
        except queue.Empty:
            pass
        self.root.after(150, self._process_messages)

    def _set_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        for button in self.action_buttons:
            button.configure(state=state)

    def _start_worker(self, target, action_name: str) -> None:
        if self.worker and self.worker.is_alive():
            messagebox.showinfo(APP_NAME, "Another action is already running.")
            return
        try:
            self._validate_common_settings()
        except ValueError as exc:
            messagebox.showerror(APP_NAME, str(exc))
            return
        self.stop_event.clear()
        self._set_busy(True)
        self.progress_value.set(0)
        self.status.set(action_name)

        def runner() -> None:
            try:
                target()
                self.messages.put(("done", "Ready" if not self.stop_event.is_set() else "Stopped"))
            except (InstagramError, ExcelStoreError, ValueError) as exc:
                self.log(f"ERROR: {exc}")
                self.messages.put(("error", str(exc)))
            except Exception as exc:
                self.log(traceback.format_exc())
                self.messages.put(("error", f"Unexpected error: {exc}"))

        self.worker = threading.Thread(target=runner, daemon=True)
        self.worker.start()

    def _validate_common_settings(self) -> None:
        start_row = int(self.start_row.get())
        if start_row < MIN_START_ROW:
            raise ValueError(f"Starting Excel row must be {MIN_START_ROW} or greater.")
        batch = int(self.batch_size.get())
        if not MIN_BATCH_SIZE <= batch <= MAX_BATCH_SIZE:
            raise ValueError(f"Batch size must be between {MIN_BATCH_SIZE} and {MAX_BATCH_SIZE}.")
        if float(self.delay_min.get()) < 2:
            raise ValueError("Minimum delay must be at least 2 seconds.")
        if float(self.delay_max.get()) < float(self.delay_min.get()):
            raise ValueError("Maximum delay cannot be lower than minimum delay.")
        if not Path(self.excel_path.get()).exists():
            raise ValueError("Select a valid Excel database file.")

    def _services(self):
        excel = ExcelStore(Path(self.excel_path.get()))
        state = StateStore(STATE_DB_PATH)
        client = InstagramClient(BROWSER_PROFILE_DIR, self.log)
        state.mark_excel_accounts(excel.usernames())
        return excel, state, client

    def open_login(self) -> None:
        self._start_worker(self._open_login_worker, "Opening Instagram")

    def _open_login_worker(self) -> None:
        _, _, client = self._services()
        client.open_login(self.stop_event)

    def scan_following(self) -> None:
        if not self.instagram_username.get().strip():
            messagebox.showerror(APP_NAME, "Enter the dedicated Instagram account username.")
            return
        self._start_worker(self._scan_following_worker, "Scanning Following list")

    def _scan_following_worker(self) -> None:
        _, state, client = self._services()
        run_id = state.start_run("scan_following")
        handles = client.scan_following(self.instagram_username.get(), self.stop_event)
        if self.stop_event.is_set():
            result = "Following scan stopped; the previous complete Following snapshot was kept."
            state.finish_run(run_id, result)
            self.log(result)
            return
        new_count = state.replace_following_snapshot(handles)
        result = f"Current Following snapshot: {len(handles)} exact accounts; {new_count} were new."
        state.finish_run(run_id, result)
        self.log(result)

    def add_new_accounts(self) -> None:
        self._start_worker(self._add_new_accounts_worker, "Adding new accounts")

    def _add_new_accounts_worker(self) -> None:
        excel, state, client = self._services()
        pending = state.pending_new_accounts(int(self.batch_size.get()))
        if not pending:
            self.log("No new scanned accounts are waiting to be added.")
            return
        for index, username in enumerate(pending, start=1):
            if self.stop_event.is_set():
                break
            self.set_progress(index - 1, len(pending), f"Adding @{username} ({index}/{len(pending)})")
            try:
                profile = client.collect_profile(username, include_join_year=False)
                excel.add_or_update_profile(profile, update_join_year=True)
                state.mark_added(username)
                state.mark_stats(username)
                exact_note = []
                if profile.followers_count is not None and not profile.followers_exact:
                    exact_note.append("followers displayed compactly")
                if profile.posts_count is not None and not profile.posts_exact:
                    exact_note.append("posts displayed compactly")
                note = f" ({'; '.join(exact_note)})" if exact_note else ""
                self.log(f"Added @{username}{note}")
            except InstagramChallenge:
                raise
            except Exception as exc:
                state.mark_stats(username, str(exc))
                self.log(f"Could not add @{username}: {exc}")
            self.set_progress(index, len(pending), f"Processed {index}/{len(pending)}")
            client.polite_delay(float(self.delay_min.get()), float(self.delay_max.get()), self.stop_event)

    def update_existing(self) -> None:
        self._start_worker(self._update_existing_worker, "Updating existing statistics")

    def _update_existing_worker(self) -> None:
        excel, state, client = self._services()
        if not state.has_following_snapshot():
            raise ValueError(
                "Run Scan Following List first. Updates are restricted to the latest exact Following list."
            )

        start_row = int(self.start_row.get())
        batch_size = int(self.batch_size.get())
        end_row = start_row + batch_size - 1
        rows = excel.usernames_in_row_range(start_row, batch_size)
        self.log(f"Updating only Excel rows {start_row}–{end_row}.")
        if not rows:
            self.log("No valid exact Instagram usernames were found in that row range.")
            return

        for index, (row, username) in enumerate(rows, start=1):
            if self.stop_event.is_set():
                break
            if not state.is_currently_following(username):
                self.log(f"Skipped row {row} (@{username}): not in the latest Following scan.")
                self.set_progress(index, len(rows), f"Processed {index}/{len(rows)}")
                continue

            self.set_progress(index - 1, len(rows), f"Updating row {row}: @{username} ({index}/{len(rows)})")
            try:
                profile = client.collect_profile(username, include_join_year=False)
                excel.update_statistics_at_row(row, username, profile)
                state.mark_stats(username)
                self.log(f"Updated row {row}: @{username}")
            except InstagramChallenge:
                raise
            except Exception as exc:
                state.mark_stats(username, str(exc))
                self.log(f"Could not update row {row} (@{username}): {exc}")
            self.set_progress(index, len(rows), f"Processed {index}/{len(rows)}")
            client.polite_delay(float(self.delay_min.get()), float(self.delay_max.get()), self.stop_event)

    def collect_joined_years(self) -> None:
        self._start_worker(self._collect_joined_years_worker, "Collecting joined years")

    def _collect_joined_years_worker(self) -> None:
        excel, state, client = self._services()
        if not state.has_following_snapshot():
            raise ValueError(
                "Run Scan Following List first. Joined-year checks are restricted to the latest exact Following list."
            )

        start_row = int(self.start_row.get())
        batch_size = int(self.batch_size.get())
        end_row = start_row + batch_size - 1
        rows = excel.usernames_in_row_range(start_row, batch_size)
        self.log(f"Checking joined years only for Excel rows {start_row}–{end_row}.")
        if not rows:
            self.log("No valid exact Instagram usernames were found in that row range.")
            return

        for index, (row, username) in enumerate(rows, start=1):
            if self.stop_event.is_set():
                break
            if not state.is_currently_following(username):
                self.log(f"Skipped row {row} (@{username}): not in the latest Following scan.")
                self.set_progress(index, len(rows), f"Processed {index}/{len(rows)}")
                continue

            self.set_progress(index - 1, len(rows), f"Checking row {row}: @{username} ({index}/{len(rows)})")
            try:
                profile = client.collect_profile(username, include_join_year=True)
                excel.update_join_year_at_row(row, username, profile.joined_year)
                state.mark_join_attempt(username)
                value = profile.joined_year if profile.joined_year is not None else "Girilemedi"
                self.log(f"Row {row}, @{username}: {value}")
            except InstagramChallenge:
                raise
            except Exception as exc:
                # Identity mismatches and navigation errors must never overwrite the row.
                state.mark_join_attempt(username, str(exc))
                self.log(f"Could not read row {row} (@{username}); nothing was written: {exc}")
            self.set_progress(index, len(rows), f"Processed {index}/{len(rows)}")
            client.polite_delay(float(self.delay_min.get()), float(self.delay_max.get()), self.stop_event)

    def stop_current(self) -> None:
        self.stop_event.set()
        self.log("Stop requested. The current action will stop at the next safe point.")

    def open_excel(self) -> None:
        path = Path(self.excel_path.get())
        if not path.exists():
            messagebox.showerror(APP_NAME, "Excel database was not found.")
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"Could not open Excel: {exc}")


def main() -> None:
    root = tk.Tk()
    try:
        ttk.Style(root).theme_use("vista")
    except tk.TclError:
        pass
    CollectorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
