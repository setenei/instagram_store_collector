from __future__ import annotations

import os
import re
from copy import copy
from pathlib import Path
from urllib.parse import urlparse

from openpyxl import load_workbook
from openpyxl.cell.cell import Cell
from openpyxl.worksheet.worksheet import Worksheet

from .models import ProfileData


REQUIRED_HEADERS = [
    "display_name",
    "social",
    "gönderi sayısı",
    "takipçi",
    "profil tarihi",
    "multi channel",
    "web url",
    "banners",
    "altyapı",
    "scale",
    "layer",
    "trendyol",
    "iletişim",
    "şehir",
    "kazıma",
    "açıklama/tür",
]

USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")
INVALID_USERNAME_VALUES = {"-", "none", "yok", "girilemedi", "bilinmiyor"}


class ExcelStoreError(RuntimeError):
    pass


class ExcelStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        if not self.path.exists():
            raise ExcelStoreError(f"Excel database was not found: {self.path}")

    @staticmethod
    def normalize_header(value: object) -> str:
        return str(value or "").strip().lower()

    @staticmethod
    def clean_username(value: object) -> str:
        """Return an exact Instagram handle or an empty string.

        Accepts @handles and instagram.com/profile links. It deliberately rejects
        display names and free text so the collector never searches for a similar
        account by name.
        """
        raw = str(value or "").strip()
        if not raw:
            return ""

        if "instagram.com" in raw.lower():
            parsed = urlparse(raw if "://" in raw else f"https://{raw}")
            parts = [part for part in parsed.path.split("/") if part]
            raw = parts[0] if parts else ""
        else:
            raw = raw.lstrip("@").strip().strip("/")
            raw = raw.split("?", 1)[0].split("#", 1)[0].strip("/")

        clean = raw.lower()
        if clean in INVALID_USERNAME_VALUES or not USERNAME_RE.fullmatch(clean):
            return ""
        return clean

    def _load(self):
        try:
            workbook = load_workbook(self.path)
        except PermissionError as exc:
            raise ExcelStoreError(
                "The Excel file is open in another program. Close it and try again."
            ) from exc
        worksheet = workbook[workbook.sheetnames[0]]
        return workbook, worksheet

    def _header_map(self, worksheet: Worksheet) -> dict[str, int]:
        mapping = {
            self.normalize_header(cell.value): cell.column
            for cell in worksheet[1]
            if cell.value is not None
        }
        missing = [name for name in REQUIRED_HEADERS if name not in mapping]
        if missing:
            raise ExcelStoreError(f"Missing Excel columns: {', '.join(missing)}")
        return mapping

    def _atomic_save(self, workbook) -> None:
        """Replace the same workbook in place without creating backup workbooks."""
        temporary = self.path.with_suffix(".tmp.xlsx")
        try:
            workbook.save(temporary)
            os.replace(temporary, self.path)
        except PermissionError as exc:
            if temporary.exists():
                temporary.unlink(missing_ok=True)
            raise ExcelStoreError(
                "The Excel file is open in another program. Close it and try again."
            ) from exc

    def usernames(self) -> list[str]:
        workbook, worksheet = self._load()
        try:
            headers = self._header_map(worksheet)
            social_column = headers["social"]
            values: list[str] = []
            for row in range(2, worksheet.max_row + 1):
                username = self.clean_username(worksheet.cell(row, social_column).value)
                if username:
                    values.append(username)
            return list(dict.fromkeys(values))
        finally:
            workbook.close()

    def usernames_in_row_range(self, start_row: int, batch_size: int) -> list[tuple[int, str]]:
        """Return exact handles from the requested physical Excel rows only."""
        if start_row < 2:
            raise ExcelStoreError("Starting row must be 2 or greater.")
        if batch_size < 1:
            raise ExcelStoreError("Batch size must be at least 1.")

        workbook, worksheet = self._load()
        try:
            headers = self._header_map(worksheet)
            social_column = headers["social"]
            end_row = start_row + batch_size - 1
            result: list[tuple[int, str]] = []
            for row in range(start_row, end_row + 1):
                username = self.clean_username(worksheet.cell(row, social_column).value)
                if username:
                    result.append((row, username))
            return result
        finally:
            workbook.close()

    def existing_username_rows(self, worksheet: Worksheet, social_column: int) -> dict[str, int]:
        result: dict[str, int] = {}
        for row in range(2, worksheet.max_row + 1):
            username = self.clean_username(worksheet.cell(row, social_column).value)
            if username:
                result.setdefault(username, row)
        return result

    @staticmethod
    def last_data_row(worksheet: Worksheet) -> int:
        for row in range(worksheet.max_row, 1, -1):
            if any(worksheet.cell(row, column).value not in (None, "") for column in range(1, 17)):
                return row
        return 1

    @staticmethod
    def copy_row_style(worksheet: Worksheet, source_row: int, destination_row: int) -> None:
        if source_row < 2:
            return
        worksheet.row_dimensions[destination_row].height = worksheet.row_dimensions[source_row].height
        for column in range(1, 17):
            source: Cell = worksheet.cell(source_row, column)
            destination: Cell = worksheet.cell(destination_row, column)
            if source.has_style:
                destination._style = copy(source._style)
            if source.number_format:
                destination.number_format = source.number_format
            destination.alignment = copy(source.alignment)
            destination.protection = copy(source.protection)

    def add_or_update_profile(self, profile: ProfileData, update_join_year: bool = True) -> int:
        workbook, worksheet = self._load()
        try:
            headers = self._header_map(worksheet)
            rows = self.existing_username_rows(worksheet, headers["social"])
            username = self.clean_username(profile.username)
            if not username:
                raise ExcelStoreError("An exact Instagram username is required.")

            row = rows.get(username)
            is_new = row is None
            if row is None:
                row = self.last_data_row(worksheet) + 1
                self.copy_row_style(worksheet, row - 1, row)

            self._write_profile_fields(worksheet, headers, row, profile)

            joined_cell = worksheet.cell(row, headers["profil tarihi"])
            if update_join_year:
                if profile.joined_year is not None:
                    joined_cell.value = int(profile.joined_year)
                    joined_cell.number_format = "0"
                elif is_new or joined_cell.value in (None, "", "Girilemedi"):
                    joined_cell.value = "Girilemedi"

            self._atomic_save(workbook)
            return row
        finally:
            workbook.close()

    @staticmethod
    def _write_profile_fields(
        worksheet: Worksheet,
        headers: dict[str, int],
        row: int,
        profile: ProfileData,
    ) -> None:
        username = ExcelStore.clean_username(profile.username)
        worksheet.cell(row, headers["social"], username)
        if profile.display_name:
            worksheet.cell(row, headers["display_name"], profile.display_name)
        if profile.posts_count is not None:
            cell = worksheet.cell(row, headers["gönderi sayısı"], int(profile.posts_count))
            cell.number_format = "0"
        if profile.followers_count is not None:
            cell = worksheet.cell(row, headers["takipçi"], int(profile.followers_count))
            cell.number_format = "0"

    def update_statistics_at_row(self, row: int, expected_username: str, profile: ProfileData) -> None:
        workbook, worksheet = self._load()
        try:
            headers = self._header_map(worksheet)
            row_username = self.clean_username(worksheet.cell(row, headers["social"]).value)
            expected = self.clean_username(expected_username)
            actual = self.clean_username(profile.username)
            if not expected or row_username != expected or actual != expected:
                raise ExcelStoreError(
                    f"Row {row} no longer contains the expected username @{expected_username}."
                )
            self._write_profile_fields(worksheet, headers, row, profile)
            self._atomic_save(workbook)
        finally:
            workbook.close()

    def update_join_year_at_row(self, row: int, expected_username: str, year: int | None) -> None:
        workbook, worksheet = self._load()
        try:
            headers = self._header_map(worksheet)
            row_username = self.clean_username(worksheet.cell(row, headers["social"]).value)
            expected = self.clean_username(expected_username)
            if not expected or row_username != expected:
                raise ExcelStoreError(
                    f"Row {row} no longer contains the expected username @{expected_username}."
                )
            cell = worksheet.cell(row, headers["profil tarihi"])
            cell.value = int(year) if year is not None else "Girilemedi"
            if year is not None:
                cell.number_format = "0"
            self._atomic_save(workbook)
        finally:
            workbook.close()
