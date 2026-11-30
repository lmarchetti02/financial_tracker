"""File-level management of the yearly database files: rename, archive, restore, delete and back up."""

import zipfile
from dataclasses import dataclass
from datetime import datetime
from logging import getLogger
from pathlib import Path

from _helpers.constants import APP_DIRECTORY, ARCHIVE_DIRECTORY_NAME, ARCHIVE_TIMESTAMP_FORMAT
from _helpers.formatting import validate_profile_name

from .config import delete_profile_appearance, get_last_selection, rename_profile_appearance, set_last_selection
from .generic import DbLocation, find_existing_profile, get_db_path, list_year_profile_pairs, parse_db_file_name

logger = getLogger("financial_tracker")


@dataclass(frozen=True)
class ArchivedItem:
    """A yearly database file that was moved into the archive folder.

    Attributes:
        path (Path): Where the archived file currently lives.
        location (`:class:DbLocation`): The year/profile the file belonged to.
        archived_at (datetime): When it was archived, read from its timestamped folder's name (or
            the file's modification time, for a file placed there by hand).
    """

    path: Path
    location: DbLocation
    archived_at: datetime


def _archive_root() -> Path:
    """Returns the folder holding every timestamped archive folder."""
    return APP_DIRECTORY / ARCHIVE_DIRECTORY_NAME


def _remove_if_empty(folder: Path) -> None:
    """Removes a timestamped archive folder once nothing is left in it."""
    if folder != _archive_root() and folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()


def rename_profile(old: str, new: str) -> str:
    """Renames a profile across every year it has data for.

    Either every year's file is renamed or, if one rename fails, none is. The last-used profile
    follows the rename. Changing only the case of a name (`personal` -> `Personal`) is allowed.

    Args:
        old (str): The existing profile, as spelled on disk.
        new (str): The new name, as typed by the user.

    Returns:
        str: The new name, stripped of surrounding whitespace.

    Raises:
        ValueError: If `new` isn't a valid profile name, `old` has no data, or another profile
            already uses `new` (ignoring case). The message is meant to be shown to the user.
    """
    logger.info("Called 'rename_profile'")

    new = validate_profile_name(new)
    years = sorted(year for year, profile in list_year_profile_pairs() if profile == old)
    if not years:
        raise ValueError(f"Profile '{old}' has no data to rename.")

    existing = find_existing_profile(new)
    if existing is not None and existing != old:
        raise ValueError(f"Profile '{existing}' already exists.")

    if new == old:
        return new

    renamed: list[tuple[Path, Path]] = []
    try:
        for year in years:
            source, target = get_db_path(DbLocation(year, old)), get_db_path(DbLocation(year, new))
            source.rename(target)
            renamed.append((source, target))
    except OSError:
        logger.debug(f"Renaming '{old}' to '{new}' failed, rolling back {len(renamed)} file(s).", exc_info=True)
        for source, target in reversed(renamed):
            target.rename(source)
        raise

    last_selection = get_last_selection()
    if last_selection is not None and last_selection[1].casefold() == old.casefold():
        set_last_selection(last_selection[0], new)
    rename_profile_appearance(old, new)

    logger.debug(f"Renamed profile '{old}' to '{new}' for years {years}.")
    return new


def archive_locations(locations: list[DbLocation]) -> Path:
    """Moves the given years/profiles' database files into a new timestamped archive folder.

    Args:
        locations (list[`:class:DbLocation`]): The years/profiles to archive.

    Returns:
        Path: The archive folder the files were moved into.

    Raises:
        ValueError: If `locations` is empty or one of them has no database file; nothing is moved.
    """
    logger.info("Called 'archive_locations'")

    sources = [get_db_path(location) for location in locations]
    _check_all_exist(sources)

    folder = _archive_root() / datetime.now().strftime(ARCHIVE_TIMESTAMP_FORMAT)
    clashes = [source.name for source in sources if (folder / source.name).exists()]
    if clashes:
        raise ValueError(f"{', '.join(clashes)} was already archived a moment ago. Try again.")

    folder.mkdir(parents=True, exist_ok=True)
    for source in sources:
        source.rename(folder / source.name)

    logger.debug(f"Archived {[source.name for source in sources]} into '{folder}'.")
    return folder


def delete_locations(locations: list[DbLocation]) -> None:
    """Permanently deletes the given years/profiles' database files.

    Args:
        locations (list[`:class:DbLocation`]): The years/profiles to delete.

    Raises:
        ValueError: If `locations` is empty or one of them has no database file; nothing is deleted.
    """
    logger.info("Called 'delete_locations'")

    paths = [get_db_path(location) for location in locations]
    _check_all_exist(paths)

    for path in paths:
        path.unlink()
    for profile in {location.profile for location in locations}:
        _forget_profile_if_gone(profile)

    logger.debug(f"Deleted {[path.name for path in paths]}.")


def _check_all_exist(paths: list[Path]) -> None:
    """Raises a user-facing `ValueError` if `paths` is empty or any of them is missing."""
    if not paths:
        raise ValueError("Nothing was selected.")

    missing = [path.name for path in paths if not path.exists()]
    if missing:
        raise ValueError(f"No database file found for {', '.join(missing)}.")


def _forget_profile_if_gone(profile: str) -> None:
    """Forgets a profile's chosen icon/color once it has no database file left, active or archived."""
    key = profile.casefold()
    remaining = [p for _, p in list_year_profile_pairs()] + [item.location.profile for item in list_archived()]
    if all(other.casefold() != key for other in remaining):
        delete_profile_appearance(profile)
        logger.debug(f"Profile '{profile}' has no data left; forgot its appearance.")


def list_archived() -> list[ArchivedItem]:
    """Lists every archived database file, most recently archived first.

    Returns:
        list[`:class:ArchivedItem`]: The archived files. Anything in the archive folder that isn't
            named like a database file is ignored.
    """
    logger.info("Called 'list_archived'")

    root = _archive_root()
    if not root.is_dir():
        return []

    items = []
    for path in root.rglob("*_data.db"):
        location = parse_db_file_name(path)
        if location is not None:
            items.append(ArchivedItem(path=path, location=location, archived_at=_archived_at(path)))

    return sorted(items, key=lambda item: (item.archived_at, item.location.year), reverse=True)


def _archived_at(path: Path) -> datetime:
    """Reads when `path` was archived from its folder's name, falling back to its modification time."""
    try:
        return datetime.strptime(path.parent.name, ARCHIVE_TIMESTAMP_FORMAT)
    except ValueError:
        return datetime.fromtimestamp(path.stat().st_mtime)


def restore_archived(item: ArchivedItem) -> DbLocation:
    """Moves an archived database file back among the active data.

    If its profile still exists in a different case, the file is restored under the existing
    spelling, so the profile doesn't split in two.

    Args:
        item (`:class:ArchivedItem`): The archived file to restore.

    Returns:
        `:class:DbLocation`: The year/profile the file was restored as.

    Raises:
        ValueError: If that year/profile exists again (ignoring case); nothing is moved.
    """
    logger.info("Called 'restore_archived'")

    profile = find_existing_profile(item.location.profile) or item.location.profile
    location = DbLocation(item.location.year, profile)
    if (location.year, location.profile) in list_year_profile_pairs():
        raise ValueError(f"{location.year} · {location.profile} already exists — archive or delete it first.")

    item.path.rename(get_db_path(location))
    _remove_if_empty(item.path.parent)

    logger.debug(f"Restored '{item.path}' as {location}.")
    return location


def delete_archived(item: ArchivedItem) -> None:
    """Permanently deletes an archived database file.

    Args:
        item (`:class:ArchivedItem`): The archived file to delete.
    """
    logger.info("Called 'delete_archived'")

    item.path.unlink()
    _remove_if_empty(item.path.parent)
    _forget_profile_if_gone(item.location.profile)

    logger.debug(f"Deleted archived '{item.path}'.")


def create_backup(destination: Path) -> Path:
    """Zips the whole data folder (every yearly database, `config.db` and the archive).

    Files are stored under a top-level folder named like the data folder, so unzipping yields a
    folder that can be dropped back in place as-is.

    Args:
        destination (Path): The zip file to write; `.zip` is appended if missing. If it lies
            inside the data folder, it isn't zipped into itself.

    Returns:
        Path: The zip file actually written.
    """
    logger.info("Called 'create_backup'")

    if destination.suffix.lower() != ".zip":
        destination = destination.with_name(f"{destination.name}.zip")

    files = sorted(
        path for path in APP_DIRECTORY.rglob("*") if path.is_file() and path.resolve() != destination.resolve()
    )
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, Path(APP_DIRECTORY.name) / path.relative_to(APP_DIRECTORY))

    logger.debug(f"Backed up {len(files)} file(s) to '{destination}'.")
    return destination
