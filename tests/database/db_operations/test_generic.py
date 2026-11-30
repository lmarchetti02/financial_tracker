"""Unit tests for `database.db_operations.generic`."""

import sqlite3 as sq
from pathlib import Path
from types import SimpleNamespace

import pytest

from _helpers.constants import DEFAULT_PROFILE_NAME, EXPENSES_DB_NAME
from database.data_structures.account import Account, AccountBalance, AccountKind
from database.data_structures.expense import Expense
from database.data_structures.holding import Holding, HoldingKind, HoldingKindTarget, HoldingRegionAllocation
from database.data_structures.income import Income
from database.data_structures.transfer import Transfer
from database.db_operations.generic import (
    DbLocation,
    WhichDb,
    add_item,
    edit_item,
    fetch_by_id,
    fetch_monthly_totals,
    fetch_monthly_totals_by,
    fetch_rows,
    find_existing_profile,
    get_db_path,
    initialize_db,
    list_profiles,
    list_year_profile_pairs,
    parse_db_file_name,
    remove_item,
)

YEAR = 2024
LOCATION = DbLocation(YEAR)


def make_expense(**overrides: object) -> Expense:
    """Builds an `:class:Expense` with sensible defaults, overridden by `overrides`."""
    defaults = {
        "month": 1,
        "day_start": 1,
        "description": "test expense",
        "category": "Food and drinks",
        "cost": 10.0,
    }
    defaults.update(overrides)
    return Expense(**defaults)


def make_income(**overrides: object) -> Income:
    """Builds an `:class:Income` with sensible defaults, overridden by `overrides`."""
    defaults = {"month": 1, "source": "Salary", "description": "test income", "amount": 100.0}
    defaults.update(overrides)
    return Income(**defaults)


class TestGetDbPath:
    """Tests for `get_db_path`."""

    def test_path_is_named_after_the_year(self) -> None:
        """The DB file name embeds the requested year and the default profile."""
        assert get_db_path(LOCATION).name == f"{YEAR}_{DEFAULT_PROFILE_NAME}_data.db"

    def test_different_years_map_to_different_files(self) -> None:
        """Two distinct years resolve to two distinct DB files."""
        assert get_db_path(DbLocation(2024)) != get_db_path(DbLocation(2025))

    def test_path_embeds_an_explicit_profile(self) -> None:
        """Passing a profile embeds it in the file name instead of the default."""
        assert get_db_path(DbLocation(YEAR, "Shared")).name == f"{YEAR}_Shared_data.db"

    def test_different_profiles_map_to_different_files(self) -> None:
        """The same year with two distinct profiles resolves to two distinct DB files."""
        assert get_db_path(DbLocation(YEAR, "Personal")) != get_db_path(DbLocation(YEAR, "Shared"))


class TestListYearProfilePairs:
    """Tests for `list_year_profile_pairs`."""

    def test_is_empty_when_no_database_exists(self) -> None:
        """With no yearly database at all, there is nothing to list."""
        assert list_year_profile_pairs() == []

    def test_lists_a_single_year_profile_pair(self) -> None:
        """A single database file is reported as its `(year, profile)` pair."""
        initialize_db(LOCATION, WhichDb.EXPENSES)

        assert list_year_profile_pairs() == [(YEAR, DEFAULT_PROFILE_NAME)]

    def test_lists_multiple_profiles_for_the_same_year(self) -> None:
        """Two profiles for the same year are both reported."""
        initialize_db(DbLocation(YEAR, "Personal"), WhichDb.EXPENSES)
        initialize_db(DbLocation(YEAR, "Shared"), WhichDb.EXPENSES)

        assert sorted(list_year_profile_pairs()) == [(YEAR, "Personal"), (YEAR, "Shared")]

    def test_lists_multiple_years(self) -> None:
        """Databases across different years are all reported."""
        initialize_db(LOCATION, WhichDb.EXPENSES)
        initialize_db(DbLocation(YEAR + 1), WhichDb.EXPENSES)

        assert sorted(list_year_profile_pairs()) == [(YEAR, DEFAULT_PROFILE_NAME), (YEAR + 1, DEFAULT_PROFILE_NAME)]


class TestParseDbFileName:
    """Tests for `parse_db_file_name`."""

    def test_round_trips_get_db_path(self) -> None:
        """A path built by `get_db_path` parses back to the same location."""
        location = DbLocation(YEAR, "Shared")

        assert parse_db_file_name(get_db_path(location)) == location

    def test_keeps_underscores_inside_the_profile(self) -> None:
        """Only the leading year and trailing `_data` are split off, so `_` stays in the profile."""
        assert parse_db_file_name(Path(f"{YEAR}_my_profile_data.db")) == DbLocation(YEAR, "my_profile")

    def test_is_none_for_an_unrelated_file(self) -> None:
        """A file not following the `{year}_{profile}_data.db` pattern isn't a database location."""
        assert parse_db_file_name(Path("config.db")) is None


class TestListProfiles:
    """Tests for `list_profiles`."""

    def test_is_empty_when_no_database_exists(self) -> None:
        """With no yearly database at all, there is no profile to list."""
        assert list_profiles() == []

    def test_lists_a_single_profile(self) -> None:
        """A single database file is reported as its profile name."""
        initialize_db(LOCATION, WhichDb.EXPENSES)

        assert list_profiles() == [DEFAULT_PROFILE_NAME]

    def test_deduplicates_a_profile_present_in_several_years(self) -> None:
        """The same profile across multiple years is reported once, not once per year."""
        initialize_db(DbLocation(YEAR, "Personal"), WhichDb.EXPENSES)
        initialize_db(DbLocation(YEAR + 1, "Personal"), WhichDb.EXPENSES)

        assert list_profiles() == ["Personal"]

    def test_returns_the_profiles_sorted(self) -> None:
        """The list is sorted, so the phone's picker order is stable between launches."""
        initialize_db(DbLocation(YEAR, "Shared"), WhichDb.EXPENSES)
        initialize_db(DbLocation(YEAR, "Personal"), WhichDb.EXPENSES)

        assert list_profiles() == ["Personal", "Shared"]


class TestFindExistingProfile:
    """Tests for `find_existing_profile`."""

    def test_is_none_when_no_database_exists(self) -> None:
        """With no yearly database at all, no name can match a profile."""
        assert find_existing_profile("Personal") is None

    def test_returns_the_on_disk_spelling_for_a_different_case(self) -> None:
        """A name differing only by case resolves to the profile's spelling on disk."""
        initialize_db(DbLocation(YEAR, "Personal"), WhichDb.EXPENSES)

        assert find_existing_profile("pERSONAL") == "Personal"

    def test_returns_an_exact_match_unchanged(self) -> None:
        """A name already spelled as on disk comes back as-is."""
        initialize_db(DbLocation(YEAR, "Shared"), WhichDb.EXPENSES)

        assert find_existing_profile("Shared") == "Shared"

    def test_is_none_for_an_unknown_profile(self) -> None:
        """A name matching no existing profile, in any case, is reported as new."""
        initialize_db(DbLocation(YEAR, "Personal"), WhichDb.EXPENSES)

        assert find_existing_profile("Shared") is None


class TestFetchRows:
    """Tests for `fetch_rows`."""

    def test_yields_the_id_and_row_of_every_item(self) -> None:
        """With no filter or sort, every row in the table is yielded."""
        initialize_db(LOCATION, WhichDb.EXPENSES)
        add_item(LOCATION, make_expense(description="first"))
        add_item(LOCATION, make_expense(description="second"))

        ids = [row_id for row_id, _ in fetch_rows(LOCATION, EXPENSES_DB_NAME, Expense)]

        assert ids == [1, 2]

    def test_filters_by_month(self) -> None:
        """Only rows matching the given month are yielded."""
        initialize_db(LOCATION, WhichDb.EXPENSES)
        add_item(LOCATION, make_expense(month=1))
        add_item(LOCATION, make_expense(month=2))

        results = list(fetch_rows(LOCATION, EXPENSES_DB_NAME, Expense, month=2))

        assert [row_id for row_id, _ in results] == [2]

    def test_filters_by_extra_filters(self) -> None:
        """`extra_filters` restricts rows to those matching the given column/value pair."""
        initialize_db(LOCATION, WhichDb.EXPENSES)
        add_item(LOCATION, make_expense(category="Food and drinks"))
        add_item(LOCATION, make_expense(category="Travel"))

        results = list(fetch_rows(LOCATION, EXPENSES_DB_NAME, Expense, extra_filters=[("category", "Travel")]))

        assert [row_id for row_id, _ in results] == [2]

    def test_combines_several_extra_filters(self) -> None:
        """Every pair in `extra_filters` must match for a row to be yielded."""
        initialize_db(LOCATION, WhichDb.EXPENSES)
        add_item(LOCATION, make_expense(category="Travel", paid_with="Visa"))
        add_item(LOCATION, make_expense(category="Travel", paid_with="Amex"))
        add_item(LOCATION, make_expense(category="Food and drinks", paid_with="Visa"))

        filters = [("category", "Travel"), ("paid_with", "Visa")]
        results = list(fetch_rows(LOCATION, EXPENSES_DB_NAME, Expense, extra_filters=filters))

        assert [row_id for row_id, _ in results] == [1]

    def test_a_none_filter_value_matches_null(self) -> None:
        """A `None` value in `extra_filters` keeps the rows whose column is NULL."""
        initialize_db(LOCATION, WhichDb.EXPENSES)
        add_item(LOCATION, make_expense(paid_with="Visa"))
        add_item(LOCATION, make_expense())

        results = list(fetch_rows(LOCATION, EXPENSES_DB_NAME, Expense, extra_filters=[("paid_with", None)]))

        assert [row_id for row_id, _ in results] == [2]

    def test_sorts_according_to_the_given_sort_config(self) -> None:
        """Rows are ordered per `sort.sql_command`."""
        initialize_db(LOCATION, WhichDb.EXPENSES)
        add_item(LOCATION, make_expense(cost=30.0))
        add_item(LOCATION, make_expense(cost=10.0))
        sort = SimpleNamespace(sql_command="cost ASC")

        ids = [row_id for row_id, _ in fetch_rows(LOCATION, EXPENSES_DB_NAME, Expense, sort=sort)]

        assert ids == [2, 1]


class TestFetchMonthlyTotals:
    """Tests for `fetch_monthly_totals`."""

    def test_sums_the_column_per_month_for_the_given_filter(self) -> None:
        """Values for the requested filter are summed per month; other values are excluded."""
        initialize_db(LOCATION, WhichDb.EXPENSES)
        add_item(LOCATION, make_expense(month=1, category="Food and drinks", cost=10.0))
        add_item(LOCATION, make_expense(month=1, category="Food and drinks", cost=5.0))
        add_item(LOCATION, make_expense(month=3, category="Food and drinks", cost=7.0))
        add_item(LOCATION, make_expense(month=1, category="Travel", cost=100.0))

        totals = fetch_monthly_totals(LOCATION, EXPENSES_DB_NAME, "cost", "category", "Food and drinks")

        assert totals[0] == pytest.approx(15.0)
        assert totals[1] == pytest.approx(0.0)
        assert totals[2] == pytest.approx(7.0)

    def test_sums_the_column_across_all_values_when_no_filter_is_given(self) -> None:
        """Omitting `filter_column`/`filter_value` sums the column across every row."""
        initialize_db(LOCATION, WhichDb.EXPENSES)
        add_item(LOCATION, make_expense(month=1, category="Food and drinks", cost=10.0))
        add_item(LOCATION, make_expense(month=1, category="Travel", cost=5.0))
        add_item(LOCATION, make_expense(month=3, category="Travel", cost=7.0))

        totals = fetch_monthly_totals(LOCATION, EXPENSES_DB_NAME, "cost")

        assert totals[0] == pytest.approx(15.0)
        assert totals[1] == pytest.approx(0.0)
        assert totals[2] == pytest.approx(7.0)


class TestFetchMonthlyTotalsBy:
    """Tests for `fetch_monthly_totals_by`."""

    def test_sums_the_column_per_month_for_every_group(self) -> None:
        """Each group value gets its own per-month totals."""
        initialize_db(LOCATION, WhichDb.EXPENSES)
        add_item(LOCATION, make_expense(month=1, category="Food and drinks", cost=10.0))
        add_item(LOCATION, make_expense(month=1, category="Food and drinks", cost=5.0))
        add_item(LOCATION, make_expense(month=3, category="Food and drinks", cost=7.0))
        add_item(LOCATION, make_expense(month=1, category="Travel", cost=100.0))

        totals = fetch_monthly_totals_by(LOCATION, EXPENSES_DB_NAME, "cost", "category")

        assert set(totals) == {"Food and drinks", "Travel"}
        assert totals["Food and drinks"][[0, 1, 2]] == pytest.approx([15.0, 0.0, 7.0])
        assert totals["Travel"][0] == pytest.approx(100.0)
        assert totals["Travel"].shape == (12,)

    def test_matches_one_filtered_query_per_group(self) -> None:
        """The grouped result equals `fetch_monthly_totals` run once per group value."""
        initialize_db(LOCATION, WhichDb.EXPENSES)
        for month, category, cost in [(1, "Travel", 3.5), (2, "Travel", 4.25), (2, "Taxes", 9.0), (12, "Taxes", 1.0)]:
            add_item(LOCATION, make_expense(month=month, category=category, cost=cost))

        totals = fetch_monthly_totals_by(LOCATION, EXPENSES_DB_NAME, "cost", "category")

        for category in ("Travel", "Taxes"):
            expected = fetch_monthly_totals(LOCATION, EXPENSES_DB_NAME, "cost", "category", category)
            assert totals[category] == pytest.approx(expected)

    def test_is_empty_when_the_table_has_no_rows(self) -> None:
        """An empty table yields an empty mapping rather than an error."""
        initialize_db(LOCATION, WhichDb.EXPENSES)

        assert fetch_monthly_totals_by(LOCATION, EXPENSES_DB_NAME, "cost", "category") == {}


class TestInitializeDb:
    """Tests for `initialize_db`."""

    def test_creates_a_table_for_each_db_kind(self) -> None:
        """Initializing every `:enum:WhichDb` member creates all three tables in the shared file."""
        for db in WhichDb:
            initialize_db(LOCATION, db)

        with sq.connect(get_db_path(LOCATION)) as connection:
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}

        assert {"expenses", "income", "transfers"} <= tables

    def test_is_idempotent(self) -> None:
        """Calling `initialize_db` twice for the same DB does not raise."""
        initialize_db(LOCATION, WhichDb.EXPENSES)
        initialize_db(LOCATION, WhichDb.EXPENSES)  # must not raise

    def test_creates_a_month_index(self) -> None:
        """Every DB kind gets an index on its `month` column."""
        initialize_db(LOCATION, WhichDb.EXPENSES)

        with sq.connect(get_db_path(LOCATION)) as connection:
            indexes = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='index'")}

        assert "idx_month" in indexes

    @pytest.mark.parametrize(
        ("db", "index_name"),
        [
            (WhichDb.EXPENSES, "idx_category"),
            (WhichDb.INCOMES, "idx_source"),
            (WhichDb.TRANSFERS, "idx_kind"),
            (WhichDb.ACCOUNT_BALANCES, "idx_account_id"),
        ],
    )
    def test_creates_the_domain_specific_index(self, db: WhichDb, index_name: str) -> None:
        """Each DB kind gets its own extra index (category/source/kind/account_id)."""
        initialize_db(LOCATION, db)

        with sq.connect(get_db_path(LOCATION)) as connection:
            indexes = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='index'")}

        assert index_name in indexes

    def test_does_not_create_a_month_index_for_accounts(self) -> None:
        """`Account` has no `month` column, so it must not get an `idx_month`."""
        initialize_db(LOCATION, WhichDb.ACCOUNTS)

        with sq.connect(get_db_path(LOCATION)) as connection:
            indexes = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='index'")}

        assert "idx_month" not in indexes

    def test_backfills_columns_missing_from_an_already_existing_table(self) -> None:
        """A `transfers` table created before `day`/`fee`/`fee_expense_id` existed gets them added."""
        with sq.connect(get_db_path(LOCATION)) as connection:
            connection.execute(
                "CREATE TABLE transfers ("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "month INTEGER NOT NULL, "
                "kind TEXT NOT NULL, "
                "description TEXT NOT NULL, "
                "source TEXT, "
                "destination TEXT, "
                "amount REAL NOT NULL)"
            )
            connection.execute(
                "INSERT INTO transfers (month, kind, description, source, destination, amount) "
                "VALUES (3, 'LOAN', 'legacy transfer', 'Bank A', NULL, 50.0)"
            )

        initialize_db(LOCATION, WhichDb.TRANSFERS)

        transfer = fetch_by_id(LOCATION, WhichDb.TRANSFERS, 1)
        assert transfer.day == 1
        assert transfer.fee is None
        assert transfer.fee_expense_id is None


class TestAddItem:
    """Tests for `add_item`."""

    def test_inserts_a_row_that_can_be_fetched_back(self) -> None:
        """A newly added item is retrievable via `fetch_by_id` afterwards."""
        initialize_db(LOCATION, WhichDb.EXPENSES)
        expense = make_expense(cost=42.0)

        add_item(LOCATION, expense)

        assert fetch_by_id(LOCATION, WhichDb.EXPENSES, 1) == expense

    def test_persists_enum_fields_by_name(self) -> None:
        """An enum field is stored as its `.name`, not its numeric value."""
        initialize_db(LOCATION, WhichDb.ACCOUNTS)
        add_item(LOCATION, Account(name="Checking", kind=AccountKind.CASH))

        with sq.connect(get_db_path(LOCATION)) as connection:
            row = connection.execute("SELECT kind FROM accounts WHERE id = 1").fetchone()

        assert row[0] == "CASH"

    def test_rejects_an_unsupported_item_type(self) -> None:
        """An item whose type isn't a registered `:class:DataContainer` subclass is rejected."""
        with pytest.raises(ValueError, match="Unsupported item type"):
            add_item(LOCATION, "not a data container")

    def test_a_non_default_profile_is_stored_in_its_own_database(self) -> None:
        """An item added under a non-default profile doesn't show up in the default profile's data."""
        shared_location = DbLocation(YEAR, "Shared")
        initialize_db(shared_location, WhichDb.EXPENSES)
        initialize_db(LOCATION, WhichDb.EXPENSES)

        add_item(shared_location, make_expense())

        assert list(fetch_rows(shared_location, EXPENSES_DB_NAME, Expense))
        assert not list(fetch_rows(LOCATION, EXPENSES_DB_NAME, Expense))


class TestFetchById:
    """Tests for `fetch_by_id`."""

    def test_reconstructs_the_stored_object(self) -> None:
        """The fetched object is equal to the one that was originally added."""
        initialize_db(LOCATION, WhichDb.TRANSFERS)
        transfer = Transfer(month=3, kind="Loan", description="loan", source="Bank A", amount=50.0)

        add_item(LOCATION, transfer)

        assert fetch_by_id(LOCATION, WhichDb.TRANSFERS, 1) == transfer

    @pytest.mark.parametrize("db", list(WhichDb))
    def test_round_trips_every_db_kind(self, db: WhichDb) -> None:
        """Every `:enum:WhichDb` member reconstructs the item that was added to it."""
        items = {
            WhichDb.EXPENSES: make_expense(),
            WhichDb.INCOMES: make_income(),
            WhichDb.TRANSFERS: Transfer(month=3, kind="Loan", description="loan", source="Bank A", amount=50.0),
            WhichDb.ACCOUNTS: Account(name="Checking", kind=AccountKind.CASH),
            WhichDb.ACCOUNT_BALANCES: AccountBalance(account_id=1, month=2, balance=100.0),
            WhichDb.HOLDINGS: Holding(
                name="World ETF", ticker="VWCE.DE", kind=HoldingKind.STOCKS, issuer="Vanguard", currency="USD"
            ),
            WhichDb.HOLDING_REGION_ALLOCATIONS: HoldingRegionAllocation(holding_id=1, region="EU", percentage=40.0),
            WhichDb.HOLDING_KIND_TARGETS: HoldingKindTarget(kind=HoldingKind.BONDS, percentage=30.0),
        }
        initialize_db(LOCATION, db)

        row_id = add_item(LOCATION, items[db])

        assert fetch_by_id(LOCATION, db, row_id) == items[db]

    def test_unknown_id_raises_value_error(self) -> None:
        """A missing row raises a clear `ValueError` rather than crashing on an internal `None`."""
        initialize_db(LOCATION, WhichDb.EXPENSES)

        with pytest.raises(ValueError, match="No item with id"):
            fetch_by_id(LOCATION, WhichDb.EXPENSES, 999)


class TestRemoveItem:
    """Tests for `remove_item`."""

    def test_removes_an_existing_row(self) -> None:
        """A successful removal returns `True` and the row is no longer fetchable."""
        initialize_db(LOCATION, WhichDb.EXPENSES)
        add_item(LOCATION, make_expense())

        assert remove_item(LOCATION, WhichDb.EXPENSES, 1) is True
        with pytest.raises(ValueError, match="No item with id"):
            fetch_by_id(LOCATION, WhichDb.EXPENSES, 1)

    def test_returns_false_for_a_nonexistent_row(self) -> None:
        """Removing an ID that doesn't exist returns `False` instead of raising."""
        initialize_db(LOCATION, WhichDb.EXPENSES)

        assert remove_item(LOCATION, WhichDb.EXPENSES, 999) is False


class TestEditItem:
    """Tests for `edit_item`."""

    def test_updates_only_the_changed_fields(self) -> None:
        """Only the fields that differ between `old` and `new` are written to the row."""
        initialize_db(LOCATION, WhichDb.EXPENSES)
        original = make_expense(cost=10.0, description="old")
        add_item(LOCATION, original)
        updated = make_expense(cost=20.0, description="old")

        assert edit_item(LOCATION, 1, original, updated) is True
        assert fetch_by_id(LOCATION, WhichDb.EXPENSES, 1) == updated

    def test_rejects_mismatched_types(self) -> None:
        """`old` and `new` must be instances of the same `:class:DataContainer` subclass."""
        with pytest.raises(ValueError, match="same type"):
            edit_item(LOCATION, 1, make_expense(), make_income())

    def test_rejects_an_unsupported_item_type(self) -> None:
        """An item type that isn't a registered `:class:DataContainer` subclass is rejected."""
        with pytest.raises(ValueError, match="Unsupported item type"):
            edit_item(LOCATION, 1, "a", "a")

    def test_a_no_op_edit_is_a_harmless_no_op(self) -> None:
        """When `old` and `new` are identical, `edit_item` returns `True` without touching the row."""
        initialize_db(LOCATION, WhichDb.EXPENSES)
        expense = make_expense()
        add_item(LOCATION, expense)

        assert edit_item(LOCATION, 1, expense, make_expense()) is True
        assert fetch_by_id(LOCATION, WhichDb.EXPENSES, 1) == expense
