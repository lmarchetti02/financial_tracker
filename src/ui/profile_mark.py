"""A profile's mark: a filled circle in its color holding its icon or first letter, and the dialog to pick both."""

import zlib
from collections.abc import Callable
from logging import getLogger

import flet as ft

import database as db

from .colors import PROFILE_COLORS, PROFILE_DARK_GLYPH_KEYS, PROFILE_GLYPH_COLOR, PROFILE_GLYPH_DARK_COLOR
from .common import current_db_location
from .typography import caption, subheading

logger = getLogger("financial_tracker")

# the icons a profile can pick, keyed by the value stored in config.db (persisted: never rename a key)
PROFILE_ICONS: dict[str, ft.IconData] = {
    "person": ft.Icons.PERSON,
    "people": ft.Icons.PEOPLE,
    "family": ft.Icons.FAMILY_RESTROOM,
    "home": ft.Icons.HOME,
    "work": ft.Icons.WORK,
    "savings": ft.Icons.SAVINGS,
    "travel": ft.Icons.FLIGHT,
    "car": ft.Icons.DIRECTIONS_CAR,
    "school": ft.Icons.SCHOOL,
    "pets": ft.Icons.PETS,
    "heart": ft.Icons.FAVORITE,
    "star": ft.Icons.STAR,
}

# radius of the mark in front of a profile's name; the rail and the dropdown use their own
MARK_RADIUS = 16

# radius of the open profile's mark at the top of the side navigation
RAIL_MARK_RADIUS = 20

type Appearances = dict[str, db.ProfileAppearance]


def auto_color_key(profile: str) -> str:
    """Picks a profile's color from its name, so it never changes when other profiles come and go."""
    keys = list(PROFILE_COLORS)
    return keys[zlib.crc32(profile.casefold().encode()) % len(keys)]


def resolve_appearance(profile: str, appearances: Appearances) -> tuple[str, str | None]:
    """Resolves a profile's color key and icon key, falling back to the automatic look.

    A key that's no longer known (e.g. an icon removed from `PROFILE_ICONS`) counts as unset.

    Args:
        profile (str): The profile, in any case.
        appearances (dict[str, `:class:ProfileAppearance`]): As returned by `db.fetch_profile_appearances()`.

    Returns:
        tuple[str, str | None]: The color key, and the icon key or `None` for the first letter.
    """
    appearance = appearances.get(profile.casefold())
    color = appearance.color if appearance is not None else None
    icon = appearance.icon if appearance is not None else None

    return (
        color if color in PROFILE_COLORS else auto_color_key(profile),
        icon if icon in PROFILE_ICONS else None,
    )


def profile_mark(profile: str, appearances: Appearances, radius: float = MARK_RADIUS) -> ft.Control:
    """Builds a profile's mark: a circle in its color with its icon, or its first letter if it has none.

    Args:
        profile (str): The profile, as spelled on disk.
        appearances (dict[str, `:class:ProfileAppearance`]): As returned by `db.fetch_profile_appearances()`.
        radius (float): The circle's radius.
    """
    color_key, icon_key = resolve_appearance(profile, appearances)
    return _mark(profile, color_key, icon_key, radius)


def build_open_profile_badge(page: ft.Page, on_click: Callable[[ft.Event], None]) -> ft.Control:
    """Builds the open year/profile's badge for the top of the side navigation: its mark over the year.

    Args:
        page (ft.Page): The flet `Page` object, with a year/profile already selected.
        on_click (Callable[[ft.Event], None]): Called when the badge is clicked (back to the welcome page).
    """
    location = current_db_location(page)
    return ft.Container(
        content=ft.Column(
            controls=[
                profile_mark(location.profile, db.fetch_profile_appearances(), RAIL_MARK_RADIUS),
                caption(str(location.year), color=None),
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=4,
            tight=True,
        ),
        tooltip=f"{location.year} · {location.profile} — switch year/profile",
        padding=ft.Padding(left=8, top=12, right=8, bottom=8),
        border_radius=8,
        on_click=on_click,
    )


def _mark(profile: str, color_key: str, icon_key: str | None, radius: float) -> ft.Control:
    """Draws a mark from already-resolved keys."""
    glyph_color = PROFILE_GLYPH_DARK_COLOR if color_key in PROFILE_DARK_GLYPH_KEYS else PROFILE_GLYPH_COLOR
    glyph = (
        ft.Icon(PROFILE_ICONS[icon_key], color=glyph_color, size=radius * 1.1)
        if icon_key is not None
        else subheading(profile[:1].upper(), color=glyph_color)
    )
    return ft.CircleAvatar(content=glyph, bgcolor=PROFILE_COLORS[color_key], radius=radius)


def show_appearance_dialog(
    page: ft.Page, profile: str, appearances: Appearances, on_changed: Callable[[], None]
) -> None:
    """Shows the dialog picking a profile's icon and color, with a live preview.

    Args:
        page (ft.Page): The flet `Page` object.
        profile (str): The profile, as spelled on disk.
        appearances (dict[str, `:class:ProfileAppearance`]): As returned by `db.fetch_profile_appearances()`.
        on_changed (Callable[[], None]): Called after the appearance was saved.
    """
    logger.info("Called 'show_appearance_dialog'")

    stored = appearances.get(profile.casefold())
    # `None` means automatic: the auto color, or the first letter
    chosen: dict[str, str | None] = {
        "color": stored.color if stored is not None and stored.color in PROFILE_COLORS else None,
        "icon": stored.icon if stored is not None and stored.icon in PROFILE_ICONS else None,
    }

    preview = ft.Container()
    icon_choices = ft.Row(wrap=True, spacing=6, run_spacing=6, width=340)
    color_choices = ft.Row(wrap=True, spacing=6, run_spacing=6, width=340)

    def pick(kind: str, key: str | None) -> None:
        """Records a choice and redraws the dialog."""
        chosen[kind] = key
        redraw()
        page.update()

    def choice(content: ft.Control, selected: bool, tooltip: str, on_click: Callable[[ft.Event], None]) -> ft.Control:
        """Builds one selectable cell, outlined when it's the current choice."""
        return ft.Container(
            content=content,
            width=44,
            height=44,
            alignment=ft.Alignment.CENTER,
            border_radius=22,
            border=ft.Border.all(3 if selected else 1, ft.Colors.ON_SURFACE if selected else ft.Colors.OUTLINE_VARIANT),
            tooltip=tooltip,
            on_click=on_click,
        )

    def redraw() -> None:
        """Rebuilds the preview and both rows of choices from `chosen`."""
        color_key = chosen["color"] or auto_color_key(profile)
        preview.content = _mark(profile, color_key, chosen["icon"], radius=28)

        icon_choices.controls = [
            choice(
                subheading(profile[:1].upper()), chosen["icon"] is None, "First letter", lambda _: pick("icon", None)
            ),
            *(
                choice(ft.Icon(icon), chosen["icon"] == key, key.capitalize(), lambda _, key=key: pick("icon", key))
                for key, icon in PROFILE_ICONS.items()
            ),
        ]
        color_choices.controls = [
            choice(
                ft.Icon(ft.Icons.AUTORENEW, color=PROFILE_COLORS[auto_color_key(profile)]),
                chosen["color"] is None,
                "Automatic",
                lambda _: pick("color", None),
            ),
            *(
                choice(
                    ft.CircleAvatar(bgcolor=value, radius=14),
                    chosen["color"] == key,
                    key.capitalize(),
                    lambda _, key=key: pick("color", key),
                )
                for key, value in PROFILE_COLORS.items()
            ),
        ]

    def save(_: ft.Event) -> None:
        """Persists the choice, closes the dialog and lets the caller re-render."""
        db.set_profile_appearance(profile, chosen["color"], chosen["icon"])
        page.pop_dialog()
        on_changed()

    redraw()
    page.show_dialog(
        ft.AlertDialog(
            title=ft.Text(f"Icon and colour of '{profile}'"),
            content=ft.Column(
                controls=[
                    ft.Row([preview], alignment=ft.MainAxisAlignment.CENTER),
                    caption("Icon"),
                    icon_choices,
                    caption("Colour"),
                    color_choices,
                ],
                tight=True,
                width=340,
            ),
            actions=[
                ft.TextButton("Cancel", on_click=lambda _: page.pop_dialog()),
                ft.FilledButton("Save", on_click=save),
            ],
        )
    )
