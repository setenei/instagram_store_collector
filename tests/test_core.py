from pathlib import Path
from tempfile import TemporaryDirectory

from instagram_store_collector.excel_store import ExcelStore
from instagram_store_collector.instagram_client import InstagramClient, clean_username, parse_compact_number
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
        "About this account\nyesitachc\nDate joined\nJanuary 2020", "yesitachc"
    )
    assert not InstagramClient._dialog_matches_username(
        "About this account\nyesitachc_store\nDate joined\nJanuary 2020", "yesitachc"
    )


def test_exact_username_cleaning() -> None:
    assert clean_username("@Exact.Shop") == "exact.shop"
    assert clean_username("https://www.instagram.com/Exact.Shop/") == "exact.shop"
    assert clean_username("Exact Shop") == ""
    assert ExcelStore.clean_username("instagram.com/Exact.Shop/") == "exact.shop"
    assert ExcelStore.clean_username("Exact Shop") == ""


def test_excel_single_file_and_rows() -> None:
    source = Path(__file__).resolve().parents[1] / "Instagram_Store_Database.xlsx"
    with TemporaryDirectory() as temp:
        target = Path(temp) / "db.xlsx"
        target.write_bytes(source.read_bytes())
        store = ExcelStore(target)

        before_files = {path.name for path in Path(temp).iterdir()}
        before_count = len(store.usernames())
        store.add_or_update_profile(
            ProfileData(
                username="unit_test_shop",
                display_name="Unit Test Shop",
                followers_count=12345,
                posts_count=321,
            )
        )
        after_count = len(store.usernames())
        assert after_count == before_count + 1
        assert {path.name for path in Path(temp).iterdir()} == before_files

        rows = store.usernames_in_row_range(57, 20)
        assert all(57 <= row <= 76 for row, _ in rows)

        appended_row = max(row for row, username in store.usernames_in_row_range(2, 2000) if username == "unit_test_shop")
        store.update_statistics_at_row(
            appended_row,
            "unit_test_shop",
            ProfileData(username="unit_test_shop", followers_count=54321, posts_count=654),
        )
        store.update_join_year_at_row(appended_row, "unit_test_shop", 2020)


def test_following_snapshot() -> None:
    with TemporaryDirectory() as temp:
        state = StateStore(Path(temp) / "state.sqlite3")
        state.mark_excel_accounts(["old_excel_account"])
        assert not state.has_following_snapshot()
        state.replace_following_snapshot(["shop_a", "shop_b"])
        assert state.has_following_snapshot()
        assert state.following_snapshot_count() == 2
        assert state.is_currently_following("shop_a")
        assert not state.is_currently_following("old_excel_account")

        state.replace_following_snapshot(["shop_b", "shop_c"])
        assert not state.is_currently_following("shop_a")
        assert state.is_currently_following("shop_b")
        assert state.is_currently_following("shop_c")


if __name__ == "__main__":
    test_numbers()
    test_joined_year_parser()
    test_exact_username_cleaning()
    test_excel_single_file_and_rows()
    test_following_snapshot()
    print("Core tests passed.")
