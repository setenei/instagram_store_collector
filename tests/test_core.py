from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from openpyxl import Workbook, load_workbook

from instagram_store_collector.excel_store import ExcelStore, ExcelStoreError, REQUIRED_HEADERS
from instagram_store_collector.instagram_client import InstagramClient, InstagramError, clean_username, parse_compact_number
from instagram_store_collector.models import ProfileData
from instagram_store_collector.state_store import StateStore


def test_numbers() -> None:
    assert parse_compact_number("125,400") == (125400, True)
    assert parse_compact_number("125.4K") == (125400, False)
    assert parse_compact_number("1.2M") == (1200000, False)


def test_joined_year_parser() -> None:
    assert InstagramClient._parse_joined_year("About this account\nDate joined\nJanuary 2020") == 2020
    assert InstagramClient._parse_joined_year("Date joined: March 2018") == 2018
    assert InstagramClient._parse_joined_year("No date shown") is None
    assert InstagramClient._dialog_matches_username(
        "About this account\nfixture_alpha\nDate joined\nJanuary 2020", "fixture_alpha"
    )
    assert not InstagramClient._dialog_matches_username(
        "About this account\nfixture_alpha_shop\nDate joined\nJanuary 2020", "fixture_alpha"
    )


def test_exact_username_cleaning() -> None:
    for normalize in (clean_username, ExcelStore.clean_username, StateStore.clean_username):
        assert normalize("@Fixture.Alpha") == "fixture.alpha"
        assert normalize("instagram.com/Fixture.Alpha/") == "fixture.alpha"
        assert normalize("https://www.instagram.com/Fixture.Alpha/?ref=test") == "fixture.alpha"
        assert normalize("Fixture Alpha") == ""
        assert normalize("https://instagram.com.example.invalid/Fixture.Alpha/") == ""
        assert normalize("https://www.instagram.com/p/example/") == ""
        assert normalize("https://www.instagram.com/@Fixture.Alpha/") == ""
        assert normalize("https://[instagram.com/Fixture.Alpha/") == ""
    assert ExcelStore.clean_username("bilinmiyor") == ""


def test_exact_browser_profile_identity() -> None:
    client = InstagramClient(Path("unused"), lambda _: None)
    client._meta_content = lambda page, selector: page.canonical
    page = SimpleNamespace(
        url="https://www.instagram.com/fixture_alpha/",
        canonical="https://www.instagram.com/fixture_alpha/",
    )
    client._verify_exact_profile_page(page, "fixture_alpha")
    page.url = "https://www.instagram.com/fixture_alpha/other/"
    try:
        client._verify_exact_profile_page(page, "fixture_alpha")
    except InstagramError:
        pass
    else:
        raise AssertionError("A non-profile URL was accepted.")
    page.url = "https://www.instagram.com/fixture_alpha/"
    page.canonical = "https://www.instagram.com/fixture_other/"
    try:
        client._verify_exact_profile_page(page, "fixture_alpha")
    except InstagramError:
        pass
    else:
        raise AssertionError("A mismatched canonical profile URL was accepted.")


def make_workbook(path: Path) -> None:
    workbook = Workbook()
    try:
        sheet = workbook.active
        sheet.append(REQUIRED_HEADERS)
        sheet.cell(5, 2, "fixture_before")
        sheet.cell(6, 2, "fixture_in_range")
        sheet.cell(8, 2, "fixture_after")
        workbook.save(path)
    finally:
        workbook.close()


def test_excel_single_file_and_rows() -> None:
    with TemporaryDirectory() as temp:
        target = Path(temp) / "db.xlsx"
        make_workbook(target)
        store = ExcelStore(target)

        assert store.usernames_in_row_range(6, 2) == [(6, "fixture_in_range")]
        profile = ProfileData(username="fixture_appended", display_name="=1+1", followers_count=12345)
        row = store.add_or_update_profile(profile)
        assert row == 9
        assert store.add_or_update_profile(profile) == row
        assert len(store.usernames()) == 4
        assert {path.name for path in Path(temp).iterdir()} == {target.name}
        store.update_statistics_at_row(row, profile.username, ProfileData(username=profile.username, posts_count=654))
        store.update_join_year_at_row(row, profile.username, 2020)

        workbook = load_workbook(target)
        try:
            sheet = workbook.active
            assert sheet.cell(row, 1).value == "=1+1"
            assert sheet.cell(row, 1).data_type == "s"
            assert sheet.cell(row, 3).value == 654
            assert sheet.cell(row, 4).value == 12345
            assert sheet.cell(row, 5).value == 2020
        finally:
            workbook.close()


def test_row_mismatch_leaves_workbook_unchanged() -> None:
    with TemporaryDirectory() as temp:
        target = Path(temp) / "db.xlsx"
        make_workbook(target)
        store = ExcelStore(target)
        before = target.read_bytes()
        for operation in (
            lambda: store.update_statistics_at_row(6, "fixture_before", ProfileData("fixture_before")),
            lambda: store.update_statistics_at_row(6, "fixture_in_range", ProfileData("fixture_before")),
            lambda: store.update_join_year_at_row(6, "fixture_before", 2020),
        ):
            try:
                operation()
            except ExcelStoreError:
                pass
            else:
                raise AssertionError("The mismatched row was accepted.")
        assert target.read_bytes() == before


def test_following_snapshot() -> None:
    with TemporaryDirectory() as temp:
        state = StateStore(Path(temp) / "state.sqlite3")
        state.mark_excel_accounts(["fixture_old"])
        assert not state.has_following_snapshot()
        state.replace_following_snapshot(["fixture_a", "@FIXTURE_A", "fixture_b"])
        assert state.has_following_snapshot()
        assert state.following_snapshot_count() == 2
        assert state.is_currently_following("fixture_a")
        assert not state.is_currently_following("fixture_old")

        state.replace_following_snapshot(["fixture_b", "fixture_c"])
        assert not state.is_currently_following("fixture_a")
        assert state.is_currently_following("fixture_b")
        assert state.is_currently_following("fixture_c")


if __name__ == "__main__":
    tests = (
        test_numbers,
        test_joined_year_parser,
        test_exact_username_cleaning,
        test_exact_browser_profile_identity,
        test_excel_single_file_and_rows,
        test_row_mismatch_leaves_workbook_unchanged,
        test_following_snapshot,
    )
    for test in tests:
        test()
    print(f"{len(tests)} core tests passed.")
