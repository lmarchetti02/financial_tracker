"""Unit tests for `database.db_operations.storage`."""

import sqlite3 as sq
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

from _helpers.constants import ARCHIVE_DIRECTORY_NAME, ARCHIVE_TIMESTAMP_FORMAT
from database.data_structures.expense import Expense
from database.db_operations.config import (
    fetch_profile_appearances,
    get_config_db_path,
    get_last_selection,
    initialize_config_db,
    set_last_selection,
    set_profile_appearance,
)
from database.db_operations.generic import (
    DbLocation,
    WhichDb,
    add_item,
    get_db_path,
    initialize_db,
    list_year_profile_pairs,
)
from database.db_operations.storage import (
    ArchivedItem,
    archive_locations,
    create_backup,
    delete_archived,
    delete_locations,
    list_archived,
    rename_profile,
    restore_archived,
)

YEAR = 2024


@pytest.fixture(autouse=True)
def config_db() -> None:
    """Creates the config tables, as `main` always does before any of these can run."""
    initialize_config_db()


def make_location(year: int = YEAR, profile: str = "Personal") -> DbLocation:
    """Creates a database file for `year`/`profile` and returns its location."""
    location = DbLocation(year, profile)
    initialize_db(location, WhichDb.EXPENSES)
    return location


def make_archived(tmp_path: Path, file_name: str, folder_name: str = "2026-11-30 14-05-12") -> Path:
    """Places an (empty) archived file by hand and returns its path."""
    folder = tmp_path / ARCHIVE_DIRECTORY_NAME / folder_name
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / file_name
    sq.connect(path).close()
    return path


class TestRenameProfile:
    """Tests for `rename_profile`."""

    def test_renames_every_year_of_the_profile(self) -> None:
        """Each year's file moves to the new name; other profiles are untouched."""
        make_location(YEAR)
        make_location(YEAR + 1)
        make_location(YEAR, "Shared")

        rename_profile("Personal", "Family")

        assert sorted(list_year_profile_pairs()) == [(YEAR, "Family"), (YEAR, "Shared"), (YEAR + 1, "Family")]

    def test_keeps_the_data(self) -> None:
        """A renamed file still holds its rows."""
        location = make_location()
        add_item(location, Expense(month=1, day_start=1, description="x", category="Food", cost=1.0))

        rename_profile("Personal", "Family")

        with sq.connect(get_db_path(DbLocation(YEAR, "Family"))) as connection:
            assert connection.execute("SELECT COUNT(*) FROM expenses").fetchone() == (1,)

    def test_returns_the_stripped_name(self) -> None:
        """Surrounding whitespace is dropped from the new name."""
        make_location()

        assert rename_profile("Personal", "  Family ") == "Family"

    def test_moves_the_last_used_profile(self) -> None:
        """If the renamed profile was the last one used, the last selection follows it."""
        make_location()
        set_last_selection(YEAR, "Personal")

        rename_profile("Personal", "Family")

        assert get_last_selection() == (YEAR, "Family")

    def test_leaves_an_unrelated_last_selection_alone(self) -> None:
        """Renaming a profile that wasn't the last one used doesn't touch the last selection."""
        make_location(YEAR, "Shared")
        set_last_selection(YEAR, "Personal")

        rename_profile("Shared", "Family")

        assert get_last_selection() == (YEAR, "Personal")

    def test_allows_changing_only_the_case(self) -> None:
        """A case-only rename goes through, even though the filesystem may ignore case."""
        make_location(YEAR, "personal")

        rename_profile("personal", "Personal")

        assert list_year_profile_pairs() == [(YEAR, "Personal")]

    def test_rejects_a_name_another_profile_uses_in_any_case(self) -> None:
        """Renaming onto an existing profile, even spelled differently, is refused."""
        make_location(YEAR, "Personal")
        make_location(YEAR + 1, "Shared")

        with pytest.raises(ValueError, match="'Shared' already exists"):
            rename_profile("Personal", "SHARED")

    def test_rejects_an_invalid_name(self) -> None:
        """A name that can't be embedded in a file name is refused."""
        make_location()

        with pytest.raises(ValueError, match="profile name must use only"):
            rename_profile("Personal", "bad name!")

    def test_rejects_an_unknown_profile(self) -> None:
        """Renaming a profile with no data is refused."""
        with pytest.raises(ValueError, match="has no data"):
            rename_profile("Personal", "Family")

    def test_rolls_back_when_a_rename_fails(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """If one year's rename fails, the years already renamed are moved back."""
        make_location(YEAR)
        make_location(YEAR + 1)
        original_rename = Path.rename
        calls = 0

        def failing_rename(self: Path, target: Path) -> Path:
            """Fails on the second forward rename only, so the rollback itself goes through."""
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("disk full")
            return original_rename(self, target)

        monkeypatch.setattr(Path, "rename", failing_rename)

        with pytest.raises(OSError, match="disk full"):
            rename_profile("Personal", "Family")

        assert sorted(list_year_profile_pairs()) == [(YEAR, "Personal"), (YEAR + 1, "Personal")]


class TestProfileAppearanceLifecycle:
    """Tests for how `rename_profile`, `archive_locations` and the deletes keep a profile's appearance."""

    def test_rename_carries_the_appearance(self) -> None:
        """The renamed profile keeps its icon and color."""
        make_location(profile="Shared")
        set_profile_appearance("Shared", "orange", "home")

        rename_profile("Shared", "Family")

        assert set(fetch_profile_appearances()) == {"family"}

    def test_deleting_the_last_year_forgets_it(self) -> None:
        """A profile with no data left loses its appearance, so a new one by that name starts fresh."""
        location = make_location(profile="Shared")
        set_profile_appearance("Shared", "orange", "home")

        delete_locations([location])

        assert fetch_profile_appearances() == {}

    def test_deleting_one_of_several_years_keeps_it(self) -> None:
        """The profile still exists, so its appearance stays."""
        location = make_location(YEAR, "Shared")
        make_location(YEAR + 1, "Shared")
        set_profile_appearance("Shared", "orange", None)

        delete_locations([location])

        assert set(fetch_profile_appearances()) == {"shared"}

    def test_archiving_keeps_it(self) -> None:
        """An archived profile can be restored, so its appearance is kept for then."""
        location = make_location(profile="Shared")
        set_profile_appearance("Shared", "orange", None)

        archive_locations([location])

        assert set(fetch_profile_appearances()) == {"shared"}

    def test_deleting_the_last_archived_copy_forgets_it(self) -> None:
        """Once neither active nor archived data is left, the appearance goes too."""
        archive_locations([make_location(profile="Shared")])
        set_profile_appearance("Shared", "orange", None)

        delete_archived(list_archived()[0])

        assert fetch_profile_appearances() == {}


class TestArchiveLocations:
    """Tests for `archive_locations`."""

    def test_moves_the_files_into_one_timestamped_folder(self, tmp_path: Path) -> None:
        """Every archived file lands, under its own name, in a single new archive folder."""
        first, second = make_location(YEAR), make_location(YEAR + 1)

        folder = archive_locations([first, second])

        assert folder.parent == tmp_path / ARCHIVE_DIRECTORY_NAME
        datetime.strptime(folder.name, ARCHIVE_TIMESTAMP_FORMAT)  # raises if the name isn't a timestamp
        assert sorted(path.name for path in folder.iterdir()) == [
            get_db_path(first).name,
            get_db_path(second).name,
        ]

    def test_archived_files_no_longer_count_as_data(self) -> None:
        """Archived years disappear from the active year/profile list."""
        location = make_location()

        archive_locations([location])

        assert list_year_profile_pairs() == []

    def test_moves_nothing_if_one_location_is_missing(self) -> None:
        """A missing file aborts the whole archive before anything is moved."""
        location = make_location()

        with pytest.raises(ValueError, match="No database file found"):
            archive_locations([location, DbLocation(YEAR + 1)])

        assert list_year_profile_pairs() == [(YEAR, "Personal")]

    def test_rejects_an_empty_selection(self) -> None:
        """Archiving nothing is refused rather than creating an empty folder."""
        with pytest.raises(ValueError, match="Nothing was selected"):
            archive_locations([])


class TestDeleteLocations:
    """Tests for `delete_locations`."""

    def test_deletes_the_files(self) -> None:
        """The deleted years' files are gone; other years are kept."""
        first, second = make_location(YEAR), make_location(YEAR + 1)

        delete_locations([first])

        assert not get_db_path(first).exists()
        assert get_db_path(second).exists()

    def test_deletes_nothing_if_one_location_is_missing(self) -> None:
        """A missing file aborts the whole delete before anything is removed."""
        location = make_location()

        with pytest.raises(ValueError, match="No database file found"):
            delete_locations([location, DbLocation(YEAR + 1)])

        assert get_db_path(location).exists()


class TestListArchived:
    """Tests for `list_archived`."""

    def test_is_empty_without_an_archive_folder(self) -> None:
        """Nothing has been archived yet."""
        assert list_archived() == []

    def test_reads_location_and_date_from_the_path(self, tmp_path: Path) -> None:
        """The year/profile come from the file name and the date from its folder's name."""
        path = make_archived(tmp_path, f"{YEAR}_Shared_data.db")

        assert list_archived() == [
            ArchivedItem(path=path, location=DbLocation(YEAR, "Shared"), archived_at=datetime(2026, 11, 30, 14, 5, 12))
        ]

    def test_lists_the_most_recently_archived_first(self, tmp_path: Path) -> None:
        """Newer archive folders come before older ones."""
        make_archived(tmp_path, f"{YEAR}_Personal_data.db", "2025-01-01 00-00-00")
        make_archived(tmp_path, f"{YEAR + 1}_Personal_data.db", "2026-01-01 00-00-00")

        assert [item.location.year for item in list_archived()] == [YEAR + 1, YEAR]

    def test_ignores_files_not_named_like_a_database(self, tmp_path: Path) -> None:
        """Stray files (e.g. Finder's `.DS_Store`) aren't listed."""
        make_archived(tmp_path, f"{YEAR}_Personal_data.db")
        make_archived(tmp_path, "notes_data.db")

        assert [item.location for item in list_archived()] == [DbLocation(YEAR, "Personal")]

    def test_falls_back_to_the_modification_time_for_a_hand_made_folder(self, tmp_path: Path) -> None:
        """A folder whose name isn't a timestamp still lists its files, dated by modification time."""
        path = make_archived(tmp_path, f"{YEAR}_Personal_data.db", "old stuff")

        assert list_archived()[0].archived_at == datetime.fromtimestamp(path.stat().st_mtime)


class TestRestoreArchived:
    """Tests for `restore_archived`."""

    def test_round_trips_an_archived_location(self) -> None:
        """Archiving then restoring brings the year back, and the emptied folder is removed."""
        location = make_location()
        folder = archive_locations([location])

        restored = restore_archived(list_archived()[0])

        assert restored == location
        assert list_year_profile_pairs() == [(YEAR, "Personal")]
        assert not folder.exists()

    def test_refuses_when_the_location_exists_again(self) -> None:
        """A year/profile recreated after archiving blocks the restore; nothing is moved."""
        location = make_location()
        archive_locations([location])
        make_location()

        with pytest.raises(ValueError, match="already exists"):
            restore_archived(list_archived()[0])

        assert len(list_archived()) == 1

    def test_refuses_a_clash_that_differs_only_by_case(self) -> None:
        """The clash check ignores case, since the filesystem does too."""
        location = make_location(YEAR, "personal")
        archive_locations([location])
        make_location(YEAR, "Personal")

        with pytest.raises(ValueError, match="Personal already exists"):
            restore_archived(list_archived()[0])

    def test_adopts_the_existing_spelling_of_the_profile(self) -> None:
        """Restoring into a profile that now differs by case doesn't split the profile in two."""
        location = make_location(YEAR, "personal")
        archive_locations([location])
        make_location(YEAR + 1, "Personal")

        restored = restore_archived(list_archived()[0])

        assert restored == DbLocation(YEAR, "Personal")
        assert sorted(list_year_profile_pairs()) == [(YEAR, "Personal"), (YEAR + 1, "Personal")]


class TestDeleteArchived:
    """Tests for `delete_archived`."""

    def test_deletes_the_file_and_its_emptied_folder(self) -> None:
        """The archived file is gone, and so is the folder it leaves empty."""
        folder = archive_locations([make_location()])

        delete_archived(list_archived()[0])

        assert list_archived() == []
        assert not folder.exists()

    def test_keeps_a_folder_that_still_holds_other_files(self) -> None:
        """A folder shared with another archived file is kept."""
        folder = archive_locations([make_location(YEAR), make_location(YEAR + 1)])

        delete_archived(list_archived()[0])

        assert len(list_archived()) == 1
        assert folder.exists()


class TestCreateBackup:
    """Tests for `create_backup`."""

    def test_round_trips_every_file(self, tmp_path: Path) -> None:
        """The zip holds config, every year and the archive, with the same contents."""
        location = make_location(YEAR)
        add_item(location, Expense(month=1, day_start=1, description="x", category="Food", cost=1.0))
        archive_locations([make_location(YEAR - 1)])
        destination = tmp_path.parent / f"{tmp_path.name}_backup.zip"

        written = create_backup(destination)

        root = tmp_path.name
        with zipfile.ZipFile(written) as archive:
            names = set(archive.namelist())
            assert archive.read(f"{root}/{get_db_path(location).name}") == get_db_path(location).read_bytes()
        assert f"{root}/{get_config_db_path().name}" in names
        assert any(name.startswith(f"{root}/{ARCHIVE_DIRECTORY_NAME}/") for name in names)
        written.unlink()

    def test_appends_the_zip_extension(self, tmp_path: Path) -> None:
        """A destination without `.zip` gets it appended."""
        make_location()

        written = create_backup(tmp_path / "backup")

        assert written == tmp_path / "backup.zip"
        assert zipfile.is_zipfile(written)

    def test_does_not_zip_itself_when_saved_inside_the_data_folder(self, tmp_path: Path) -> None:
        """Saving the backup inside the data folder doesn't include the zip in itself."""
        make_location()

        written = create_backup(tmp_path / "backup.zip")

        with zipfile.ZipFile(written) as archive:
            assert not any(name.endswith("backup.zip") for name in archive.namelist())
