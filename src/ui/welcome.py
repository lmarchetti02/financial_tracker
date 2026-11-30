"""Welcome page of the application."""

from collections.abc import Callable
from datetime import datetime
from logging import getLogger

import flet as ft

import database as db
from _helpers.constants import DEFAULT_PROFILE_NAME
from _helpers.formatting import parse_year, validate_profile_name

from .common import build_theme_toggle, build_title_header, has_open_dialog, toggle_theme
from .data_management import (
    back_up_all_data,
    build_profile_menu,
    confirm_delete_year,
    show_archived_dialog,
    show_data_folder,
    with_year_context_menu,
)
from .profile_mark import Appearances, profile_mark
from .typography import caption, section_title, subheading

logger = getLogger("financial_tracker")

# key of the "New profile…" choice in the create dialog's profile picker; prefixed with a control
# character so it can't collide with a real profile name
NEW_PROFILE_KEY = "\x00new-profile"

# width of the profile mark + name column in front of each row of year buttons
PROFILE_LABEL_WIDTH = 200

# radius of the profile marks in the create dialog's profile picker
PICKER_MARK_RADIUS = 12

type StartCallback = Callable[[int, str], None]


def welcome_page(page: ft.Page, on_start_callback: StartCallback) -> None:
    """Renders the welcome page.

    Offers a one-click "Continue" with the last-used year/profile, a suggestion to start the new
    calendar year, one row of year buttons per existing profile, and a dialog to create a new
    year/profile. With no data at all, it explains years and profiles and offers to start right away.
    While it's shown, Cmd+N, Cmd+Shift+D, Cmd+B and Delete (on a focused year) are shortcuts.

    Args:
        page (ft.Page): The flet `Page` object.
        on_start_callback (Callable[[int, str], None]): A function that accepts the selected
            year and profile as input and produces no output.
    """
    logger.info("Called 'welcome_page'")

    def start(year: int, profile: str) -> None:
        """Wipes the welcome page and starts the app with `year`/`profile`."""
        logger.debug(f"Year {year}, profile '{profile}' has been selected")
        # the shortcuts belong to this page only
        page.on_keyboard_event = None
        page.controls.clear()
        page.update()
        on_start_callback(year, profile)

    def rerender() -> None:
        """Rebuilds the page after files changed on disk, so every list reflects them."""
        page.controls.clear()
        welcome_page(page, on_start_callback)

    async def handle_back_up(_: ft.Event) -> None:
        """Zips the whole data folder wherever the user picks."""
        await back_up_all_data(page)

    def track_focus(location: db.DbLocation | None) -> None:
        """Remembers which year button has the keyboard focus, for the Delete shortcut."""
        focused["location"] = location

    async def handle_key(e: ft.KeyboardEvent) -> None:
        """Runs the page's keyboard shortcuts, unless a dialog is open (its fields take the keys)."""
        if has_open_dialog(page):
            return

        key = e.key.upper()
        if e.meta and not e.shift and key == "N":
            open_create_dialog(None)
        # not Cmd+Shift+L: macOS's "Search With Google" service takes it before the app sees it
        elif e.meta and e.shift and key == "D":
            toggle_theme(page, theme_toggle)
        elif e.meta and not e.shift and key == "B":
            await back_up_all_data(page)
        elif key in ("DELETE", "BACKSPACE") and focused["location"] is not None:
            confirm_delete_year(page, focused["location"], rerender)

    pairs = db.list_year_profile_pairs()
    years_by_profile = _group_years_by_profile(pairs)
    last_profile, continue_pair = _resolve_last_selection(pairs)
    current_year = datetime.today().year
    appearances = db.fetch_profile_appearances()
    theme_toggle = build_theme_toggle(page)
    focused: dict[str, db.DbLocation | None] = {"location": None}

    # profile rows: the last-used profile first, the rest alphabetically
    profiles = sorted(years_by_profile, key=lambda profile: (profile != last_profile, profile))
    profile_rows = [
        _build_profile_row(
            page, profile, years_by_profile[profile], appearances, continue_pair, start, rerender, track_focus
        )
        for profile in profiles
    ]

    actions: list[ft.Control] = []
    if continue_pair is not None:
        year, profile = continue_pair
        actions.append(
            ft.FilledButton(
                f"Continue  {year} · {profile}",
                icon=ft.Icons.PLAY_ARROW,
                autofocus=True,
                on_click=lambda _: start(*continue_pair),
            )
        )
    if last_profile is not None and current_year > max(years_by_profile[last_profile]):
        actions.append(
            ft.Column(
                controls=[
                    ft.OutlinedButton(
                        f"Start {current_year} · {last_profile}",
                        icon=ft.Icons.ADD,
                        on_click=lambda _: start(current_year, last_profile),
                    ),
                    caption(_seed_hint(db.DbLocation(current_year, last_profile))),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                tight=True,
            )
        )

    def open_create_dialog(_: ft.Event | None) -> None:
        """Opens the dialog to create (or open) any year/profile."""
        _show_create_dialog(page, start, sorted(years_by_profile), last_profile, appearances)

    body_controls: list[ft.Control] = []
    if not pairs:
        body_controls.append(_build_first_run(current_year, start, open_create_dialog))
    if actions:
        body_controls.append(
            ft.Row(actions, alignment=ft.MainAxisAlignment.CENTER, vertical_alignment=ft.CrossAxisAlignment.START)
        )
    if profile_rows:
        body_controls.append(ft.Column(profile_rows, tight=True, width=680))
        body_controls.append(ft.TextButton("New year / profile", icon=ft.Icons.ADD, on_click=open_create_dialog))

    body = ft.Column(
        controls=body_controls,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        spacing=30,
        tight=True,
        scroll=ft.ScrollMode.AUTO,
    )

    # housekeeping, kept small and out of the way at the bottom
    archived = db.list_archived()
    footer_controls: list[ft.Control] = []
    if archived:
        footer_controls.append(
            ft.TextButton(
                f"Archived ({len(archived)})",
                icon=ft.Icons.INVENTORY_2,
                on_click=lambda _: show_archived_dialog(page, archived, rerender),
            )
        )
    footer_controls += [
        ft.TextButton("Back up all data", icon=ft.Icons.BACKUP, on_click=handle_back_up),
        ft.TextButton("Show data folder", icon=ft.Icons.FOLDER_OPEN, on_click=lambda _: show_data_folder()),
    ]

    # set before `page.add`, whose update is what subscribes the page to key events
    page.on_keyboard_event = handle_key
    page.add(
        ft.Column(
            controls=[
                build_title_header(theme_toggle),
                ft.Container(content=body, alignment=ft.Alignment.CENTER, expand=True),
                ft.Row(footer_controls, alignment=ft.MainAxisAlignment.CENTER),
            ],
            expand=True,
        )
    )


def _build_first_run(
    current_year: int, on_open: StartCallback, on_choose: Callable[[ft.Event], None]
) -> ft.Control:
    """Builds the first-run welcome: what years and profiles are, and a one-click start."""
    return ft.Column(
        controls=[
            section_title("Welcome"),
            ft.Text(
                "A year holds one calendar year of expenses, income, transfers and account balances.",
                text_align=ft.TextAlign.CENTER,
            ),
            ft.Text(
                "A profile keeps separate sets of data apart, e.g. 'Personal' and 'Shared'. "
                "You can add more years and profiles at any time.",
                text_align=ft.TextAlign.CENTER,
            ),
            ft.Container(height=10),
            ft.FilledButton(
                f"Start {current_year} · {DEFAULT_PROFILE_NAME}",
                icon=ft.Icons.PLAY_ARROW,
                autofocus=True,
                on_click=lambda _: on_open(current_year, DEFAULT_PROFILE_NAME),
            ),
            ft.TextButton("Choose year / profile…", on_click=on_choose),
        ],
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        tight=True,
        width=520,
    )


def _group_years_by_profile(pairs: list[tuple[int, str]]) -> dict[str, list[int]]:
    """Groups `(year, profile)` pairs into each profile's years, newest first."""
    years_by_profile: dict[str, list[int]] = {}
    for year, profile in pairs:
        years_by_profile.setdefault(profile, []).append(year)

    return {profile: sorted(years, reverse=True) for profile, years in years_by_profile.items()}


def _resolve_last_selection(pairs: list[tuple[int, str]]) -> tuple[str | None, tuple[int, str] | None]:
    """Matches the last-used year/profile against the data actually on disk.

    The profile is looked up ignoring case, since a lowercase name typed in an older version
    opens the same file on the case-insensitive filesystem.

    Returns:
        tuple[str | None, tuple[int, str] | None]: The last-used profile as spelled on disk (or
            `None` if it no longer exists), and the last-used `(year, profile)` pair (or `None` if
            that pair's database no longer exists).
    """
    last_selection = db.get_last_selection()
    if last_selection is None:
        return None, None

    year, stored_profile = last_selection
    profile = db.find_existing_profile(stored_profile)
    if profile is None:
        return None, None

    return profile, ((year, profile) if (year, profile) in pairs else None)


def _build_profile_row(
    page: ft.Page,
    profile: str,
    years: list[int],
    appearances: Appearances,
    highlighted_pair: tuple[int, str] | None,
    on_open: StartCallback,
    on_changed: Callable[[], None],
    on_focus_change: Callable[[db.DbLocation | None], None],
) -> ft.Control:
    """Builds one profile's row: its mark and name, a button per year that opens it, and its ⋮ menu.

    Right-clicking a year button offers to archive or delete that year; the ⋮ menu does the same
    for the whole profile, plus renaming it and picking its icon and colour. `on_changed`
    re-renders the page after any of these. `on_focus_change` is told which year has the focus.
    """

    def year_button(year: int) -> ft.Control:
        """Builds the button opening `year` of `profile`, highlighted if it's the last-used pair."""
        location = db.DbLocation(year, profile)
        button_class = ft.FilledTonalButton if (year, profile) == highlighted_pair else ft.OutlinedButton
        button = button_class(
            str(year),
            on_click=lambda _: on_open(year, profile),
            on_focus=lambda _: on_focus_change(location),
            on_blur=lambda _: on_focus_change(None),
        )
        return with_year_context_menu(page, button, location, on_changed)

    return ft.Row(
        controls=[
            ft.Container(
                ft.Row(
                    controls=[
                        profile_mark(profile, appearances),
                        subheading(
                            profile, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS, tooltip=profile, expand=True
                        ),
                    ],
                ),
                width=PROFILE_LABEL_WIDTH,
            ),
            ft.Row([year_button(year) for year in years], wrap=True, expand=True),
            build_profile_menu(page, profile, years, appearances, on_changed),
        ],
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )


def _seed_hint(location: db.DbLocation) -> str:
    """Describes which accounts a new `location` would be seeded with."""
    seed = db.preview_account_seed(location)
    if seed is None:
        return "It will start with no accounts."

    source_year, account_count = seed
    noun = "account" if account_count == 1 else "accounts"
    return f"{account_count} {noun} will be copied from {source_year}."


def _show_create_dialog(
    page: ft.Page,
    on_create: StartCallback,
    profiles: list[str],
    default_profile: str | None,
    appearances: Appearances,
) -> None:
    """Shows the dialog to pick a year and an existing or new profile, then starts the app with it.

    Args:
        page (ft.Page): The flet `Page` object.
        on_create (Callable[[int, str], None]): Called with the chosen year and profile.
        profiles (list[str]): The existing profiles, offered in the picker.
        default_profile (str | None): The profile preselected in the picker, if it exists.
        appearances (dict[str, `:class:ProfileAppearance`]): The profiles' marks, shown in the picker.
    """
    logger.info("Called '_show_create_dialog'")

    def read_year() -> int:
        """Parses the year field, raising `ValueError` with a user-facing message."""
        return parse_year(year_field.value or "")

    def read_profile() -> str:
        """Reads the picked profile, or validates the new one, raising `ValueError` with a user-facing message."""
        if profile_picker.value != NEW_PROFILE_KEY:
            return profile_picker.value or ""

        name = validate_profile_name(name_field.value or "")
        existing = db.find_existing_profile(name)
        if existing is not None:
            raise ValueError(f"Profile '{existing}' already exists — pick it from the list.")
        return name

    def refresh(_: ft.Event | None = None) -> None:
        """Clears field errors, shows the name field if needed, and updates the hint and button."""
        year_field.error_text = None
        name_field.error_text = None
        name_field.visible = profile_picker.value == NEW_PROFILE_KEY

        try:
            year, profile = read_year(), read_profile()
        except ValueError:
            hint_text.value = ""
            submit_button.content = "Create"
            page.update()
            return

        if (year, profile) in db.list_year_profile_pairs():
            hint_text.value = f"'{profile}' already has data for {year}."
            submit_button.content = "Open"
        else:
            location = db.DbLocation(year, profile)
            hint_text.value = f"A new database will be created for {year} · {profile}. {_seed_hint(location)}"
            submit_button.content = "Create"
        page.update()

    def step_year(delta: int) -> None:
        """Moves the year field by `delta`, restarting from the current year if it's invalid."""
        try:
            year = read_year()
        except ValueError:
            year = datetime.today().year
        year_field.value = str(max(1, year + delta))
        refresh()

    def submit(_: ft.Event) -> None:
        """Validates the fields and, if valid, closes the dialog and starts the app."""
        try:
            year = read_year()
        except ValueError as error:
            year_field.error_text = str(error)
            page.update()
            return

        try:
            profile = read_profile()
        except ValueError as error:
            name_field.error_text = str(error)
            page.update()
            return

        page.pop_dialog()
        on_create(year, profile)

    year_field = ft.TextField(
        label="Year",
        value=str(datetime.today().year),
        width=110,
        text_align=ft.TextAlign.CENTER,
        on_change=refresh,
        on_submit=submit,
    )
    profile_picker = ft.Dropdown(
        label="Profile",
        options=[
            *(
                ft.DropdownOption(
                    key=profile, text=profile, leading_icon=profile_mark(profile, appearances, PICKER_MARK_RADIUS)
                )
                for profile in profiles
            ),
            ft.DropdownOption(key=NEW_PROFILE_KEY, text="New profile…"),
        ],
        value=default_profile if default_profile in profiles else NEW_PROFILE_KEY,
        width=300,
        on_text_change=refresh,
    )
    name_field = ft.TextField(
        label="New profile name",
        # on first launch there's nothing to pick, so suggest the default profile's name
        value="" if profiles else DEFAULT_PROFILE_NAME,
        width=300,
        on_change=refresh,
        on_submit=submit,
    )
    hint_text = caption()
    submit_button = ft.FilledButton("Create", on_click=submit)

    page.show_dialog(
        ft.AlertDialog(
            title=ft.Text("New year / profile"),
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[
                            ft.IconButton(
                                ft.Icons.CHEVRON_LEFT, tooltip="Previous year", on_click=lambda _: step_year(-1)
                            ),
                            year_field,
                            ft.IconButton(
                                ft.Icons.CHEVRON_RIGHT, tooltip="Next year", on_click=lambda _: step_year(1)
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.CENTER,
                    ),
                    profile_picker,
                    name_field,
                    hint_text,
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                tight=True,
                width=320,
            ),
            actions=[ft.TextButton("Cancel", on_click=lambda _: page.pop_dialog()), submit_button],
        )
    )
    refresh()
