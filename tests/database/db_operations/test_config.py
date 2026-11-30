"""Unit tests for `database.db_operations.config`."""

import sqlite3 as sq

import pytest

from database.data_structures.expense import Expense
from database.db_operations.config import (
    LookupKind,
    ProfileAppearance,
    add_lookup_option,
    clear_app_password,
    delete_lookup_option,
    delete_profile_appearance,
    fetch_categories,
    fetch_kinds,
    fetch_lookup_options,
    fetch_profile_appearances,
    fetch_sources,
    get_config_db_path,
    get_last_selection,
    get_theme_preference,
    initialize_config_db,
    is_lookup_option_in_use,
    is_password_set,
    rename_lookup_option,
    rename_profile_appearance,
    set_app_password,
    set_last_selection,
    set_profile_appearance,
    set_theme_preference,
    verify_app_password,
)
from database.db_operations.generic import DbLocation, WhichDb, add_item, fetch_by_id, initialize_db

YEAR = 2024
LOCATION = DbLocation(YEAR)
PASSWORD = "MyPassword!1"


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


class TestGetConfigDbPath:
    """Tests for `get_config_db_path`."""

    def test_path_is_not_tied_to_any_year(self) -> None:
        """Unlike `get_db_path`, the config file has a fixed name."""
        assert get_config_db_path().name == "config.db"


class TestInitializeConfigDb:
    """Tests for `initialize_config_db`."""

    def test_seeds_categories_with_the_default_entries(self) -> None:
        """The `categories` table is seeded, including the system-reserved trading-fee entry."""
        initialize_config_db()

        options = fetch_lookup_options(LookupKind.CATEGORIES)

        names = {o.name for o in options}
        assert "Food and drinks" in names
        assert any(o.name == "Trading fee" and o.is_system for o in options)

    def test_seeds_sources_with_the_default_entries(self) -> None:
        """The `sources` table is seeded, including the system-reserved investments entry."""
        initialize_config_db()

        options = fetch_lookup_options(LookupKind.SOURCES)

        names = {o.name for o in options}
        assert "Salary" in names
        assert any(o.name == "Investments" and o.is_system for o in options)

    def test_seeds_kinds_with_the_default_entries(self) -> None:
        """The `kinds` table is seeded, including the system-reserved investment/debt/credit entries."""
        initialize_config_db()

        options = fetch_lookup_options(LookupKind.KINDS)

        names = {o.name for o in options}
        assert "Loan" in names
        assert any(o.name == "Investment" and o.is_system for o in options)
        assert any(o.name == "Debt" and o.is_system for o in options)
        assert any(o.name == "Credit" and o.is_system for o in options)

    def test_upgrades_a_pre_existing_debt_credit_entry_to_system_reserved(self) -> None:
        """A "Debt"/"Credit" row seeded before they became system-reserved gets upgraded in place."""
        initialize_config_db()
        with sq.connect(get_config_db_path()) as connection:
            connection.execute("UPDATE kinds SET is_system = 0 WHERE name IN ('Debt', 'Credit')")

        initialize_config_db()

        options = {o.name: o.is_system for o in fetch_lookup_options(LookupKind.KINDS)}
        assert options["Debt"] is True
        assert options["Credit"] is True

    def test_is_idempotent(self) -> None:
        """Calling it twice does not raise or duplicate the seeded entries."""
        initialize_config_db()
        initialize_config_db()

        options = fetch_lookup_options(LookupKind.CATEGORIES)

        assert len([o for o in options if o.name == "Food and drinks"]) == 1


class TestFetchLookupOptions:
    """Tests for `fetch_lookup_options`."""

    def test_returns_entries_sorted_alphabetically(self) -> None:
        """Entries come back ordered by name."""
        initialize_config_db()

        names = [o.name for o in fetch_lookup_options(LookupKind.KINDS)]

        assert names == sorted(names)


class TestFetchCategories:
    """Tests for `fetch_categories`."""

    def test_returns_the_seeded_category_names(self) -> None:
        """The default categories are present as plain strings."""
        initialize_config_db()

        assert "Food and drinks" in fetch_categories()


class TestFetchSources:
    """Tests for `fetch_sources`."""

    def test_returns_the_seeded_source_names(self) -> None:
        """The default sources are present as plain strings."""
        initialize_config_db()

        assert "Salary" in fetch_sources()


class TestFetchKinds:
    """Tests for `fetch_kinds`."""

    def test_returns_the_seeded_kind_names(self) -> None:
        """The default kinds are present as plain strings."""
        initialize_config_db()

        assert "Loan" in fetch_kinds()


class TestAddLookupOption:
    """Tests for `add_lookup_option`."""

    def test_adds_a_new_entry(self) -> None:
        """A new, non-system entry is appended to the lookup list."""
        initialize_config_db()

        add_lookup_option(LookupKind.CATEGORIES, "Gifts for pets")

        assert "Gifts for pets" in fetch_categories()

    def test_rejects_a_blank_name(self) -> None:
        """A blank (or whitespace-only) name is rejected."""
        initialize_config_db()

        with pytest.raises(ValueError, match="blank"):
            add_lookup_option(LookupKind.CATEGORIES, "   ")

    def test_rejects_a_duplicate_name_case_insensitively(self) -> None:
        """An entry with the same name, regardless of case, is rejected."""
        initialize_config_db()

        with pytest.raises(ValueError, match="already exists"):
            add_lookup_option(LookupKind.CATEGORIES, "food and drinks")


class TestRenameLookupOption:
    """Tests for `rename_lookup_option`."""

    def test_renames_the_entry(self) -> None:
        """The entry's name is updated in the lookup list."""
        initialize_config_db()

        rename_lookup_option(LookupKind.CATEGORIES, "Presents", "Gifts")

        names = fetch_categories()
        assert "Gifts" in names
        assert "Presents" not in names

    def test_cascades_the_rename_to_every_yearly_database(self) -> None:
        """Existing rows referencing the old name are updated to the new one."""
        initialize_config_db()
        initialize_db(LOCATION, WhichDb.EXPENSES)
        add_item(LOCATION, make_expense(category="Presents"))

        rename_lookup_option(LookupKind.CATEGORIES, "Presents", "Gifts")

        expense = fetch_by_id(LOCATION, WhichDb.EXPENSES, 1)
        assert expense.category == "Gifts"

    def test_cascades_the_rename_to_a_non_default_profile_s_database_too(self) -> None:
        """The cascade reaches every profile's database, not just the default one."""
        initialize_config_db()
        shared_location = DbLocation(YEAR, "Shared")
        initialize_db(shared_location, WhichDb.EXPENSES)
        add_item(shared_location, make_expense(category="Presents"))

        rename_lookup_option(LookupKind.CATEGORIES, "Presents", "Gifts")

        expense = fetch_by_id(shared_location, WhichDb.EXPENSES, 1)
        assert expense.category == "Gifts"

    def test_refuses_to_rename_a_system_entry(self) -> None:
        """The trading-fee category can't be renamed, since `transfers.py` depends on its name."""
        initialize_config_db()

        with pytest.raises(ValueError, match="required by the app"):
            rename_lookup_option(LookupKind.CATEGORIES, "Trading fee", "Fees")

    def test_refuses_a_blank_new_name(self) -> None:
        """A blank new name is rejected."""
        initialize_config_db()

        with pytest.raises(ValueError, match="blank"):
            rename_lookup_option(LookupKind.CATEGORIES, "Presents", "   ")

    def test_refuses_a_duplicate_new_name(self) -> None:
        """Renaming to a name that already exists (case-insensitively) is rejected."""
        initialize_config_db()

        with pytest.raises(ValueError, match="already exists"):
            rename_lookup_option(LookupKind.CATEGORIES, "Presents", "travel")


class TestIsLookupOptionInUse:
    """Tests for `is_lookup_option_in_use`."""

    def test_returns_true_when_a_yearly_database_references_the_name(self) -> None:
        """A category referenced by at least one expense row is reported as in use."""
        initialize_config_db()
        initialize_db(LOCATION, WhichDb.EXPENSES)
        add_item(LOCATION, make_expense(category="Travel"))

        assert is_lookup_option_in_use(LookupKind.CATEGORIES, "Travel") is True

    def test_returns_false_when_no_yearly_database_references_the_name(self) -> None:
        """A category with no matching rows anywhere is reported as not in use."""
        initialize_config_db()
        initialize_db(LOCATION, WhichDb.EXPENSES)
        add_item(LOCATION, make_expense(category="Travel"))

        assert is_lookup_option_in_use(LookupKind.CATEGORIES, "Education") is False

    def test_reaches_a_non_default_profile_s_database_too(self) -> None:
        """A category referenced only in a non-default profile's database is still found."""
        initialize_config_db()
        shared_location = DbLocation(YEAR, "Shared")
        initialize_db(shared_location, WhichDb.EXPENSES)
        add_item(shared_location, make_expense(category="Travel"))

        assert is_lookup_option_in_use(LookupKind.CATEGORIES, "Travel") is True


class TestDeleteLookupOption:
    """Tests for `delete_lookup_option`."""

    def test_deletes_an_unused_entry(self) -> None:
        """An entry with no referencing rows anywhere is deleted, returning `True`."""
        initialize_config_db()

        assert delete_lookup_option(LookupKind.CATEGORIES, "Presents") is True
        assert "Presents" not in fetch_categories()

    def test_refuses_to_delete_a_system_entry(self) -> None:
        """The trading-fee category can't be deleted, returning `False` without touching it."""
        initialize_config_db()

        assert delete_lookup_option(LookupKind.CATEGORIES, "Trading fee") is False
        assert "Trading fee" in fetch_categories()

    def test_refuses_to_delete_an_entry_still_in_use(self) -> None:
        """A category still referenced by an expense row is not deleted, returning `False`."""
        initialize_config_db()
        initialize_db(LOCATION, WhichDb.EXPENSES)
        add_item(LOCATION, make_expense(category="Travel"))

        assert delete_lookup_option(LookupKind.CATEGORIES, "Travel") is False
        assert "Travel" in fetch_categories()


class TestThemePreference:
    """Tests for `get_theme_preference`/`set_theme_preference`."""

    def test_defaults_to_light_when_unset(self) -> None:
        """Before any preference is saved, the theme defaults to light."""
        initialize_config_db()

        assert get_theme_preference() == "light"

    def test_persists_and_returns_the_set_value(self) -> None:
        """A saved preference round-trips back through `get_theme_preference`."""
        initialize_config_db()

        set_theme_preference("dark")

        assert get_theme_preference() == "dark"

    def test_overwrites_a_previously_set_value(self) -> None:
        """Setting the preference again replaces the previous value rather than erroring."""
        initialize_config_db()

        set_theme_preference("dark")
        set_theme_preference("light")

        assert get_theme_preference() == "light"


class TestLastSelection:
    """Tests for `get_last_selection`/`set_last_selection`."""

    def test_returns_none_when_unset(self) -> None:
        """Before any selection is saved, there is nothing to report."""
        initialize_config_db()

        assert get_last_selection() is None

    def test_persists_and_returns_the_set_value(self) -> None:
        """A saved selection round-trips back through `get_last_selection`."""
        initialize_config_db()

        set_last_selection(YEAR, "Shared")

        assert get_last_selection() == (YEAR, "Shared")

    def test_overwrites_a_previously_set_value(self) -> None:
        """Setting the selection again replaces the previous value rather than erroring."""
        initialize_config_db()

        set_last_selection(YEAR, "Shared")
        set_last_selection(YEAR + 1, "Personal")

        assert get_last_selection() == (YEAR + 1, "Personal")


class TestFetchProfileAppearances:
    """Tests for `fetch_profile_appearances`."""

    def test_is_empty_by_default(self) -> None:
        """No profile has a chosen icon or color until one is saved."""
        initialize_config_db()

        assert fetch_profile_appearances() == {}

    def test_keys_by_the_casefolded_profile(self) -> None:
        """Profiles match ignoring case, so callers look them up casefolded."""
        initialize_config_db()
        set_profile_appearance("Personal", "blue", None)

        assert fetch_profile_appearances() == {"personal": ProfileAppearance(color="blue", icon=None)}


class TestSetProfileAppearance:
    """Tests for `set_profile_appearance`."""

    def test_round_trips_the_color_and_icon(self) -> None:
        """A saved appearance is read back as-is."""
        initialize_config_db()

        set_profile_appearance("Shared", "orange", "home")

        assert fetch_profile_appearances()["shared"] == ProfileAppearance(color="orange", icon="home")

    def test_overwrites_a_previous_choice(self) -> None:
        """Saving again replaces the previous appearance."""
        initialize_config_db()

        set_profile_appearance("Shared", "orange", "home")
        set_profile_appearance("Shared", None, "work")

        assert fetch_profile_appearances()["shared"] == ProfileAppearance(color=None, icon="work")

    def test_matches_the_profile_ignoring_case(self) -> None:
        """`personal` and `Personal` are the same profile on disk, so they share one appearance."""
        initialize_config_db()

        set_profile_appearance("Personal", "blue", None)
        set_profile_appearance("personal", "red", None)

        assert fetch_profile_appearances() == {"personal": ProfileAppearance(color="red", icon=None)}

    def test_forgets_the_profile_when_both_are_automatic(self) -> None:
        """Going back to the automatic color and the first letter leaves nothing stored."""
        initialize_config_db()
        set_profile_appearance("Shared", "orange", "home")

        set_profile_appearance("Shared", None, None)

        assert fetch_profile_appearances() == {}


class TestRenameProfileAppearance:
    """Tests for `rename_profile_appearance`."""

    def test_moves_the_appearance_to_the_new_name(self) -> None:
        """After a rename, the appearance is found under the new name only."""
        initialize_config_db()
        set_profile_appearance("Shared", "orange", "home")

        rename_profile_appearance("Shared", "Family")

        assert fetch_profile_appearances() == {"family": ProfileAppearance(color="orange", icon="home")}

    def test_allows_changing_only_the_case(self) -> None:
        """A case-only rename keeps the appearance."""
        initialize_config_db()
        set_profile_appearance("shared", "orange", None)

        rename_profile_appearance("shared", "Shared")

        assert fetch_profile_appearances() == {"shared": ProfileAppearance(color="orange", icon=None)}

    def test_does_nothing_for_a_profile_without_one(self) -> None:
        """Renaming a profile that kept the automatic look stores nothing."""
        initialize_config_db()

        rename_profile_appearance("Shared", "Family")

        assert fetch_profile_appearances() == {}


class TestDeleteProfileAppearance:
    """Tests for `delete_profile_appearance`."""

    def test_forgets_only_that_profile(self) -> None:
        """The other profiles keep their appearance."""
        initialize_config_db()
        set_profile_appearance("Shared", "orange", None)
        set_profile_appearance("Personal", "blue", None)

        delete_profile_appearance("SHARED")

        assert fetch_profile_appearances() == {"personal": ProfileAppearance(color="blue", icon=None)}


class TestIsPasswordSet:
    """Tests for `is_password_set`."""

    def test_is_false_on_a_fresh_config_database(self) -> None:
        """The startup lock is opt-in, so a new install has no password."""
        initialize_config_db()

        assert not is_password_set()

    def test_is_true_once_a_password_has_been_set(self) -> None:
        """Setting a password flips the flag the welcome page gates on."""
        initialize_config_db()

        set_app_password(PASSWORD)

        assert is_password_set()


class TestSetAppPassword:
    """Tests for `set_app_password`."""

    def test_stores_neither_the_plaintext_nor_a_reusable_value(self) -> None:
        """Nothing in `preferences` may contain the password itself."""
        initialize_config_db()

        set_app_password(PASSWORD)

        with sq.connect(get_config_db_path()) as connection:
            values = [row[0] for row in connection.execute("SELECT value FROM preferences")]

        assert values  # the salt/hash rows exist
        assert all(PASSWORD not in value for value in values)

    def test_setting_again_invalidates_the_previous_password(self) -> None:
        """Re-setting replaces both the salt and the hash rather than adding a second password."""
        initialize_config_db()

        set_app_password(PASSWORD)
        set_app_password("AnotherPass!2")

        assert not verify_app_password(PASSWORD)
        assert verify_app_password("AnotherPass!2")

    def test_rejects_a_password_breaking_the_rules(self) -> None:
        """The `ValueError` from `validate_password` propagates for the settings page to show."""
        initialize_config_db()

        with pytest.raises(ValueError, match="at least 10 characters"):
            set_app_password("Short!1")

        assert not is_password_set()


class TestVerifyAppPassword:
    """Tests for `verify_app_password`."""

    def test_accepts_the_password_that_was_set(self) -> None:
        """The stored salt/hash pair round-trips back to a successful check."""
        initialize_config_db()

        set_app_password(PASSWORD)

        assert verify_app_password(PASSWORD)

    def test_rejects_a_wrong_password(self) -> None:
        """A near-miss doesn't unlock the app."""
        initialize_config_db()

        set_app_password(PASSWORD)

        assert not verify_app_password("MyPassword!2")

    def test_is_false_when_no_password_is_set(self) -> None:
        """With no password stored there's nothing to match, so callers must check `is_password_set` first."""
        initialize_config_db()

        assert not verify_app_password(PASSWORD)


class TestClearAppPassword:
    """Tests for `clear_app_password`."""

    def test_removes_an_existing_password(self) -> None:
        """Clearing takes the app back to starting unlocked."""
        initialize_config_db()
        set_app_password(PASSWORD)

        clear_app_password()

        assert not is_password_set()
        assert not verify_app_password(PASSWORD)

    def test_is_a_no_op_when_no_password_is_set(self) -> None:
        """Clearing twice, or on a fresh install, doesn't error."""
        initialize_config_db()

        clear_app_password()
        clear_app_password()

        assert not is_password_set()
