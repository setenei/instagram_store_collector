"""Offline regression cases for data boundaries and interrupted writes."""

import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from openpyxl import Workbook, load_workbook

from instagram_store_collector.create_example_workbook import create_example_workbook
from instagram_store_collector.excel_store import ExcelStore, ExcelStoreError, REQUIRED_HEADERS
from instagram_store_collector.models import ProfileData
from instagram_store_collector.state_store import StateStore
from instagram_store_collector.ui import CollectorApp


class CollectorFailureTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "fixture.xlsx"

    def test_synthetic_workbook_matches_schema_and_preserves_empty_row(self):
        create_example_workbook(self.path)
        original = self.path.read_bytes()
        with self.assertRaises(FileExistsError):
            create_example_workbook(self.path)
        self.assertEqual(self.path.read_bytes(), original)
        store = ExcelStore(self.path)
        self.assertEqual(
            store.usernames_in_row_range(2, 4),
            [(2, "synthetic_fixture_a"), (4, "synthetic_fixture_b"), (5, "synthetic_fixture_c")],
        )
        workbook = load_workbook(self.path)
        try:
            self.assertEqual([cell.value for cell in workbook.active[1]], REQUIRED_HEADERS)
        finally:
            workbook.close()

    def test_missing_headers_refuse_updates(self):
        workbook = Workbook()
        try:
            workbook.active.append(REQUIRED_HEADERS[:-1])
            workbook.save(self.path)
        finally:
            workbook.close()
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ExcelStoreError, "Missing Excel columns"):
            ExcelStore(self.path).add_or_update_profile(ProfileData("synthetic_new"))
        self.assertEqual(self.path.read_bytes(), before)

    def test_corrupt_workbook_never_replaced(self):
        invalid = b"This is not an Excel zip archive."
        self.path.write_bytes(invalid)
        with self.assertRaisesRegex(ExcelStoreError, "not a readable Excel workbook"):
            ExcelStore(self.path).add_or_update_profile(ProfileData("synthetic_new"))
        self.assertEqual(self.path.read_bytes(), invalid)

    def test_failed_atomic_replacement_preserves_original_and_cleans_staging(self):
        create_example_workbook(self.path)
        before = self.path.read_bytes()
        store = ExcelStore(self.path)
        with patch("instagram_store_collector.excel_store.os.replace", side_effect=PermissionError):
            with self.assertRaises(ExcelStoreError):
                store.add_or_update_profile(ProfileData("synthetic_new"))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_missing_profile_fields_preserve_existing_workbook_values(self):
        create_example_workbook(self.path)
        store = ExcelStore(self.path)
        profile = ProfileData("synthetic_fixture_a")
        store.update_statistics_at_row(2, profile.username, profile)
        store.add_or_update_profile(profile)
        workbook = load_workbook(self.path)
        try:
            self.assertEqual([cell.value for cell in workbook.active[2]][:5],
                             ["Example Store A", profile.username, 12, 120, 2021])
        finally:
            workbook.close()

    def test_cancelled_scan_does_not_replace_last_complete_snapshot(self):
        state = StateStore(self.path.with_suffix(".sqlite3"))
        state.replace_following_snapshot(["synthetic_previous"])
        stop = Event()

        def interrupted_scan(username, stop_event):
            stop_event.set()
            return ["synthetic_partial"]

        logs = []
        app = SimpleNamespace(
            _services=lambda: (None, state, SimpleNamespace(scan_following=interrupted_scan)),
            instagram_username=SimpleNamespace(get=lambda: "synthetic_owner"),
            stop_event=stop, log=logs.append,
        )
        CollectorApp._scan_following_worker(app)
        self.assertTrue(state.is_currently_following("synthetic_previous"))
        self.assertFalse(state.is_currently_following("synthetic_partial"))
        self.assertEqual(state.following_snapshot_count(), 1)
        self.assertIn("previous complete", logs[0])

    def test_snapshot_failure_rolls_back_existing_membership(self):
        state = StateStore(self.path.with_suffix(".sqlite3"))
        state.replace_following_snapshot(["synthetic_previous"])
        with state._connect() as conn:
            conn.execute(
                "CREATE TRIGGER reject_fixture BEFORE INSERT ON accounts "
                "WHEN NEW.username = 'synthetic_error' "
                "BEGIN SELECT RAISE(ABORT, 'fixture rejection'); END"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            state.replace_following_snapshot(["synthetic_error"])
        self.assertTrue(state.is_currently_following("synthetic_previous"))
        self.assertFalse(state.is_currently_following("synthetic_error"))
        self.assertEqual(state.following_snapshot_count(), 1)
