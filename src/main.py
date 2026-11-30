"""The heart of the app."""

from logging import getLogger

import flet as ft

import database as db
from _helpers import setup_logger
from _helpers.constants import APP_DIRECTORY
from ui.accounts import accounts_view
from ui.expenses import expenses_view
from ui.home import home_view
from ui.inbox import review_inbox, sync_lookups_for_phone
from ui.income import income_view
from ui.lock import lock_screen
from ui.portfolio import portfolio_view
from ui.profile_mark import build_open_profile_badge
from ui.settings import settings_view
from ui.transfers import transfers_view
from ui.typography import FONT_ASSET, FONT_FAMILY, build_theme
from ui.welcome import welcome_page

logger = getLogger("financial_tracker")


def initialize_tracker(page: ft.Page, selected_year: int, selected_profile: str) -> None:
    """Prepares the databases for `selected_year`/`selected_profile` and renders the main layout."""
    logger.info("Called 'initialize_tracker'")

    # save selected year/profile for current session
    page.session.store.set("selected_year", selected_year)
    page.session.store.set("selected_profile", selected_profile)

    # create data dir if it doesn't exist
    APP_DIRECTORY.mkdir(exist_ok=True, parents=True)

    # create db if it doesn't exists
    location = db.DbLocation(selected_year, selected_profile)
    for which in db.WhichDb:
        db.initialize_db(location, which)

    # carry over accounts (not balances) from the most recent prior year, if any
    db.seed_accounts_for_new_year(location)

    # remember this selection for the next time the app starts
    db.set_last_selection(selected_year, selected_profile)

    def refresh_layout() -> None:
        """Re-renders the main layout, so imported rows show up in the home totals."""
        page.controls.clear()
        startup_layout(page)
        page.update()

    # start home
    startup_layout(page)
    page.update()

    # keep the iPhone Shortcut's pickers in step with the real lists, then review whatever it
    # captured while the app was closed
    sync_lookups_for_phone()
    review_inbox(page, on_imported=refresh_layout)


def startup_layout(page: ft.Page) -> None:
    """Renders the main page."""
    # index of the page currently on screen, so re-clicking its destination doesn't rebuild it
    shown_index = 0

    def menu_change(e: ft.Event) -> None:
        """Controls navigation between pages."""
        nonlocal shown_index
        index = e.control.selected_index

        # the rail fires on every tap, including the destination already selected: rebuilding that
        # page would throw away its filters, sort and half-filled form
        if index == shown_index:
            logger.debug(f"Page {index} already shown, ignoring navigation")
            return
        shown_index = index

        match index:
            case 0:
                main_content.content = home_view(page)
                logger.debug("Home view selected")
            case 1:
                main_content.content = expenses_view(page)
                logger.debug("Add expense view selected")
            case 2:
                main_content.content = income_view(page)
                logger.debug("Income view selected")
            case 3:
                main_content.content = transfers_view(page)
                logger.debug("Transfers view selected")
            case 4:
                main_content.content = accounts_view(page)
                logger.debug("Accounts view selected")
            case 5:
                main_content.content = portfolio_view(page)
                logger.debug("Portfolio view selected")
            case 6:
                main_content.content = settings_view(page, go_to_welcome)
                logger.debug("Settings view selected")

        page.update()

    def go_to_welcome(_: ft.Event) -> None:
        """Wipes the page and returns to the welcome/year-profile-selection screen."""
        page.controls.clear()
        page.update()
        welcome_page(page, lambda year, profile: initialize_tracker(page, year, profile))

    side_menu = ft.NavigationRail(
        selected_index=0,
        label_type=ft.NavigationRailLabelType.ALL,
        # the open profile's mark and year; clicking it switches year/profile, like Settings does
        leading=build_open_profile_badge(page, go_to_welcome),
        destinations=[
            ft.NavigationRailDestination(icon=ft.Icons.HOME, label="Home"),
            ft.NavigationRailDestination(icon=ft.Icons.CREDIT_CARD_OUTLINED, label="Expenses"),
            ft.NavigationRailDestination(icon=ft.Icons.MONEY, label="Income"),
            ft.NavigationRailDestination(icon=ft.Icons.PEOPLE, label="Transfers"),
            ft.NavigationRailDestination(icon=ft.Icons.ACCOUNT_BALANCE_OUTLINED, label="Accounts"),
            ft.NavigationRailDestination(icon=ft.Icons.PIE_CHART_OUTLINE, label="Portfolio"),
            ft.NavigationRailDestination(icon=ft.Icons.SETTINGS, label="Settings"),
        ],
        on_change=menu_change,
    )

    main_content = ft.Container(content=home_view(page), expand=True, padding=20)

    home_layout = ft.Row(
        controls=[
            side_menu,
            ft.VerticalDivider(width=1),
            main_content,
        ],
        expand=True,
    )

    page.add(home_layout)


def main(page: ft.Page):
    """Entry point of the application."""
    setup_logger()
    db.initialize_config_db()

    page.title = "Financial Tracker"
    page.vertical_alignment = ft.MainAxisAlignment.START
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
    page.window.full_screen = True
    page.theme_mode = ft.ThemeMode.DARK if db.get_theme_preference() == "dark" else ft.ThemeMode.LIGHT
    page.fonts = {FONT_FAMILY: FONT_ASSET}
    page.theme = build_theme()

    def start(year: int, profile: str) -> None:
        """Prepares and renders the tracker for the year/profile picked on the welcome page."""
        initialize_tracker(page, year, profile)

    # the welcome page is gated behind the lock screen only at launch: returning to it from
    # settings ("Change Year/Profile") stays inside the already-unlocked session
    if db.is_password_set():
        lock_screen(page, lambda: welcome_page(page, start))
    else:
        welcome_page(page, start)


ft.run(main)
