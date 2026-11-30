"""Actions managing the data files themselves: rename, archive, restore, delete, back up, show in Finder."""

import subprocess
from collections.abc import Callable
from datetime import date
from logging import getLogger
from pathlib import Path

import flet as ft

import database as db
from _helpers.constants import APP_DIRECTORY, MONTHS

from .common import show_alert, show_confirm_dialog
from .profile_mark import Appearances, show_appearance_dialog
from .typography import caption

logger = getLogger("financial_tracker")

# called after a change on disk, so the caller can re-render whatever lists the data
type OnChanged = Callable[[], None]


def _label(location: db.DbLocation) -> str:
    """Formats a year/profile the way the welcome page shows it."""
    return f"{location.year} · {location.profile}"


def _apply(page: ft.Page, action: Callable[[], object], on_changed: OnChanged, failure_title: str) -> None:
    """Runs a file action, alerting on failure and calling `on_changed` on success."""
    try:
        action()
    except (ValueError, OSError) as error:
        logger.debug(f"{failure_title}: {error}")
        show_alert(page, failure_title, str(error))
        return

    on_changed()


def build_profile_menu(
    page: ft.Page, profile: str, years: list[int], appearances: Appearances, on_changed: OnChanged
) -> ft.Control:
    """Builds the ⋮ menu at the end of a profile's row: its icon and colour, or rename/archive/delete it whole.

    Args:
        page (ft.Page): The flet `Page` object.
        profile (str): The profile, as spelled on disk.
        years (list[int]): Every year the profile has data for.
        appearances (dict[str, `:class:ProfileAppearance`]): As returned by `db.fetch_profile_appearances()`.
        on_changed (Callable[[], None]): Called after the files or the profile's appearance have changed.
    """
    locations = [db.DbLocation(year, profile) for year in years]
    span = f"{len(years)} year" if len(years) == 1 else f"{len(years)} years"

    return ft.PopupMenuButton(
        icon=ft.Icons.MORE_VERT,
        tooltip=f"Manage '{profile}'",
        items=[
            ft.PopupMenuItem(
                "Icon and colour…",
                icon=ft.Icons.PALETTE,
                on_click=lambda _: show_appearance_dialog(page, profile, appearances, on_changed),
            ),
            ft.PopupMenuItem(
                "Rename profile…",
                icon=ft.Icons.EDIT,
                on_click=lambda _: show_rename_dialog(page, profile, on_changed),
            ),
            ft.PopupMenuItem(
                "Archive profile",
                icon=ft.Icons.ARCHIVE,
                on_click=lambda _: confirm_archive(page, locations, f"all {span} of '{profile}'", on_changed),
            ),
            ft.PopupMenuItem(
                "Delete profile…",
                icon=ft.Icons.DELETE_FOREVER,
                on_click=lambda _: show_typed_delete_dialog(
                    page,
                    f"Delete '{profile}'?",
                    f"This permanently deletes all {span} of '{profile}'. It can't be undone.",
                    profile,
                    lambda: db.delete_locations(locations),
                    on_changed,
                ),
            ),
        ],
    )


def with_year_context_menu(
    page: ft.Page, button: ft.Control, location: db.DbLocation, on_changed: OnChanged
) -> ft.Control:
    """Wraps a year button so right-clicking it offers to archive or delete that year.

    Args:
        page (ft.Page): The flet `Page` object.
        button (ft.Control): The year's button.
        location (`:class:DbLocation`): The year/profile the button opens.
        on_changed (Callable[[], None]): Called after the files have changed.
    """
    label = _label(location)
    actions: list[Callable[[], None]] = [
        lambda: confirm_archive(page, [location], label, on_changed),
        lambda: confirm_delete_year(page, location, on_changed),
    ]

    def handle_select(e: ft.ContextMenuSelectEvent) -> None:
        """Runs the action of the picked item."""
        if e.item_index is not None:
            actions[e.item_index]()

    return ft.ContextMenu(
        content=button,
        secondary_items=[
            ft.PopupMenuItem(f"Archive {label}", icon=ft.Icons.ARCHIVE),
            ft.PopupMenuItem(f"Delete {label}…", icon=ft.Icons.DELETE_FOREVER),
        ],
        on_select=handle_select,
    )


def confirm_delete_year(page: ft.Page, location: db.DbLocation, on_changed: OnChanged) -> None:
    """Asks to type the profile name, then permanently deletes one year of it.

    Args:
        page (ft.Page): The flet `Page` object.
        location (`:class:DbLocation`): The year/profile to delete.
        on_changed (Callable[[], None]): Called after the files have changed.
    """
    label = _label(location)
    show_typed_delete_dialog(
        page,
        f"Delete {label}?",
        f"This permanently deletes {label}. It can't be undone.",
        location.profile,
        lambda: db.delete_locations([location]),
        on_changed,
    )


def confirm_archive(page: ft.Page, locations: list[db.DbLocation], description: str, on_changed: OnChanged) -> None:
    """Asks for confirmation, then archives `locations`.

    Args:
        page (ft.Page): The flet `Page` object.
        locations (list[`:class:DbLocation`]): The years/profiles to archive.
        description (str): What's being archived, in words, e.g. "2025 · Personal".
        on_changed (Callable[[], None]): Called after the files have changed.
    """

    def handle_yes(_: ft.Event) -> None:
        """Closes the dialog and archives."""
        page.pop_dialog()
        _apply(page, lambda: db.archive_locations(locations), on_changed, "Couldn't archive")

    show_confirm_dialog(
        page,
        "Archive?",
        f"Archive {description}? It disappears from the app, and can be restored from 'Archived'.",
        handle_yes,
    )


def show_rename_dialog(page: ft.Page, profile: str, on_changed: OnChanged) -> None:
    """Shows the dialog renaming `profile` across every year.

    Args:
        page (ft.Page): The flet `Page` object.
        profile (str): The profile to rename, as spelled on disk.
        on_changed (Callable[[], None]): Called after the files have changed.
    """
    logger.info("Called 'show_rename_dialog'")

    def submit(_: ft.Event) -> None:
        """Closes the dialog and renames, alerting if the name is refused."""
        # close this dialog first: an alert shown on top of an open dialog never appears
        page.pop_dialog()
        _apply(page, lambda: db.rename_profile(profile, name_field.value or ""), on_changed, "Couldn't rename")

    name_field = ft.TextField(label="New name", value=profile, autofocus=True, width=300, on_submit=submit)

    page.show_dialog(
        ft.AlertDialog(
            title=ft.Text(f"Rename '{profile}'"),
            content=ft.Column(
                controls=[
                    name_field,
                    caption(
                        f"Expenses still waiting in the iPhone inbox for '{profile}' will need their profile "
                        "re-picked when you import them."
                    ),
                ],
                tight=True,
                width=320,
            ),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _: page.pop_dialog()),
                ft.FilledButton("Rename", on_click=submit),
            ],
        )
    )


def show_typed_delete_dialog(
    page: ft.Page, title: str, message: str, expected: str, delete: Callable[[], object], on_changed: OnChanged
) -> None:
    """Shows a delete confirmation whose button only enables once `expected` is typed exactly.

    Args:
        page (ft.Page): The flet `Page` object.
        title (str): The dialog's title.
        message (str): What will be deleted.
        expected (str): The text to type (the profile name) to enable "Delete".
        delete (Callable[[], object]): Performs the deletion; may raise `ValueError`/`OSError`.
        on_changed (Callable[[], None]): Called after the files have changed.
    """
    logger.info("Called 'show_typed_delete_dialog'")

    def handle_change(_: ft.Event) -> None:
        """Enables "Delete" only while the typed text matches exactly."""
        delete_button.disabled = confirm_field.value != expected
        page.update()

    def handle_delete(_: ft.Event) -> None:
        """Closes the dialog and deletes, if the typed text still matches."""
        if confirm_field.value != expected:
            return
        page.pop_dialog()
        _apply(page, delete, on_changed, "Couldn't delete")

    confirm_field = ft.TextField(
        label=f"Type '{expected}' to confirm",
        autofocus=True,
        width=300,
        on_change=handle_change,
        on_submit=handle_delete,
    )
    delete_button = ft.TextButton(
        "Delete",
        icon=ft.Icons.DELETE_FOREVER,
        disabled=True,
        style=ft.ButtonStyle(
            color={ft.ControlState.DISABLED: ft.Colors.ON_SURFACE_VARIANT, ft.ControlState.DEFAULT: ft.Colors.ERROR},
            icon_color={
                ft.ControlState.DISABLED: ft.Colors.ON_SURFACE_VARIANT,
                ft.ControlState.DEFAULT: ft.Colors.ERROR,
            },
        ),
        on_click=handle_delete,
    )

    page.show_dialog(
        ft.AlertDialog(
            title=ft.Text(title),
            content=ft.Column(controls=[ft.Text(message), confirm_field], tight=True, width=320),
            actions=[ft.TextButton("Cancel", on_click=lambda _: page.pop_dialog()), delete_button],
        )
    )


def show_archived_dialog(page: ft.Page, items: list[db.ArchivedItem], on_changed: OnChanged) -> None:
    """Lists the archived years/profiles, each with Restore and Delete permanently.

    Args:
        page (ft.Page): The flet `Page` object.
        items (list[`:class:ArchivedItem`]): The archived files, as listed by `db.list_archived()`.
        on_changed (Callable[[], None]): Called after the files have changed.
    """
    logger.info("Called 'show_archived_dialog'")

    def restore(item: db.ArchivedItem) -> None:
        """Closes the list and asks whether to restore `item`."""
        page.pop_dialog()

        def handle_yes(_: ft.Event) -> None:
            """Closes the confirmation and restores."""
            page.pop_dialog()
            _apply(page, lambda: db.restore_archived(item), on_changed, "Couldn't restore")

        show_confirm_dialog(page, "Restore?", f"Restore {_label(item.location)}?", handle_yes)

    def delete(item: db.ArchivedItem) -> None:
        """Closes the list and asks to type the profile name before deleting `item` for good."""
        page.pop_dialog()
        label = _label(item.location)
        show_typed_delete_dialog(
            page,
            f"Delete archived {label}?",
            f"This permanently deletes the archived copy of {label}. It can't be undone.",
            item.location.profile,
            lambda: db.delete_archived(item),
            on_changed,
        )

    def row(item: db.ArchivedItem) -> ft.Control:
        """Builds one archived file's row."""
        archived_at = item.archived_at
        return ft.Row(
            controls=[
                ft.Text(_label(item.location), expand=True),
                caption(f"archived {archived_at.day} {MONTHS[archived_at.month - 1]} {archived_at.year}"),
                ft.IconButton(ft.Icons.RESTORE, tooltip="Restore", on_click=lambda _: restore(item)),
                ft.IconButton(
                    ft.Icons.DELETE_FOREVER,
                    icon_color=ft.Colors.ERROR,
                    tooltip="Delete permanently",
                    on_click=lambda _: delete(item),
                ),
            ],
        )

    page.show_dialog(
        ft.AlertDialog(
            title=ft.Text("Archived"),
            content=ft.Column(controls=[row(item) for item in items], tight=True, width=460, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Close", on_click=lambda _: page.pop_dialog())],
        )
    )


async def back_up_all_data(page: ft.Page) -> None:
    """Asks where to save, then zips the whole data folder there.

    This is a coroutine because the save dialog is: callers must hand Flet an `async def` handler
    awaiting it, since a plain lambda returning this coroutine would never be awaited.

    Args:
        page (ft.Page): The flet `Page` object.
    """
    logger.info("Called 'back_up_all_data'")

    path = await ft.FilePicker().save_file(
        dialog_title="Back up all data",
        file_name=f"Financial Tracker backup {date.today().isoformat()}.zip",
        file_type=ft.FilePickerFileType.CUSTOM,
        allowed_extensions=["zip"],
    )
    if not path:
        logger.debug("Backup cancelled.")
        return

    try:
        written = db.create_backup(Path(path))
    except OSError as error:
        show_alert(page, "Backup failed", str(error))
        return

    show_alert(page, "Backup saved", f"All data was saved to:\n{written}")


def show_data_folder() -> None:
    """Opens the data folder in Finder."""
    logger.info("Called 'show_data_folder'")

    APP_DIRECTORY.mkdir(parents=True, exist_ok=True)
    subprocess.run(["open", str(APP_DIRECTORY)], check=False)
