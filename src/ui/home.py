"""Implementation of the home layout."""

from collections.abc import Callable
from datetime import date
from logging import getLogger

import flet as ft
import numpy as np
from flet_datatable2 import DataColumn2

import database as db
from _helpers.constants import MONTHS
from _helpers.formatting import format_amount
from plotting import show_net_worth_summary, show_savings_pie, show_savings_summary

from .common import build_styled_data_table, current_db_location
from .colors import HOME_ACCENT, MUTED_COLOR
from .typography import caption, page_title, section_title

logger = getLogger("financial_tracker")

def _build_card_note(location: db.DbLocation, format_eur: Callable[[float], str]) -> ft.Control | None:
    """Builds the note on how much is still owed on credit cards, or `None` if the year has no cards.

    The balance shown is the current month's for the current year, and December's for any other
    year. Card purchases are already counted in the Expenses row, so the note only tells how much
    of that spending hasn't left the bank account yet.
    """
    logger.info("Called '_build_card_note'")

    today = date.today()
    month = today.month if location.year == today.year else 12
    card_balances = db.fetch_card_balances(location, month)
    if not card_balances:
        return None

    total = sum(balance for _, balance in card_balances)
    text = f"Owed on credit cards at the end of {MONTHS[month - 1]}: € {format_eur(total)}"
    if len(card_balances) > 1:
        breakdown = ", ".join(f"{name} € {format_eur(balance)}" for name, balance in card_balances)
        text += f" ({breakdown})"
    text += " - already counted in Expenses."

    return ft.Row(
        [ft.Icon(ft.Icons.CREDIT_CARD, size=16, color=MUTED_COLOR), caption(text, italic=True)],
        alignment=ft.MainAxisAlignment.CENTER,
    )


def home_view(page: ft.Page) -> ft.Control:
    """Implementation of the home view."""
    logger.info("Called 'home_view'")

    location = current_db_location(page)

    income = db.fetch_income_totals(location)
    expenses = db.fetch_expense_totals(location)
    net_savings = income - expenses

    savings_rate = np.zeros_like(income)
    np.divide(net_savings, income, out=savings_rate, where=income != 0)
    savings_rate *= 100
    savings_rate = np.clip(savings_rate, 0, None)

    # the yearly rate is the share of the year's income saved, not a sum or mean of the monthly rates
    total_income, total_expenses, total_net_savings = income.sum(), expenses.sum(), net_savings.sum()
    total_savings_rate = max(total_net_savings / total_income * 100, 0) if total_income != 0 else 0.0

    logger.debug(f"Income per month:\n{income}")
    logger.debug(f"Expenses per month:\n{expenses}")
    logger.debug(f"Net savings per month:\n{net_savings}")
    logger.debug(f"Savings rate per month:\n{savings_rate}")

    def build_savings_columns() -> list[DataColumn2]:
        """Builds a blank label column, one numeric column per month, then the yearly total."""
        return (
            [DataColumn2(label=ft.Text(""), fixed_width=170)]
            + [DataColumn2(label=ft.Text(month), numeric=True) for month in MONTHS]
            + [DataColumn2(label=ft.Text("Total"), numeric=True)]
        )

    def build_savings_row(
        label: str, values: np.ndarray, total: float, formatter: Callable[[float], str]
    ) -> ft.DataRow:
        """Builds a `:class:DataRow` with a label, one formatted cell per month, then the bold yearly total."""
        return ft.DataRow(
            cells=[ft.DataCell(ft.Text(label))]
            + [ft.DataCell(ft.Text(formatter(v))) for v in values]
            + [ft.DataCell(ft.Text(formatter(total), weight=ft.FontWeight.BOLD))]
        )

    def build_net_worth_columns() -> list[DataColumn2]:
        """Builds a blank label column, the previous year, then one numeric column per month."""
        return [
            DataColumn2(label=ft.Text(""), fixed_width=170),
            DataColumn2(label=ft.Text(str(location.year - 1)), numeric=True),
        ] + [DataColumn2(label=ft.Text(month), numeric=True) for month in MONTHS]

    def build_net_worth_row(
        label: str,
        previous_year_value: float,
        values: np.ndarray,
        formatter: Callable[[float], str],
        bold: bool = False,
    ) -> ft.DataRow:
        """Builds a `:class:DataRow` with a label, the previous year's value, then one cell per month."""
        weight = ft.FontWeight.BOLD if bold else None
        return ft.DataRow(
            cells=[
                ft.DataCell(ft.Text(label, weight=weight)),
                ft.DataCell(ft.Text(formatter(previous_year_value), weight=weight)),
            ]
            + [ft.DataCell(ft.Text(formatter(v), weight=weight)) for v in values]
        )

    def format_eur(value: float) -> str:
        """Formats a home-page EUR value, rounded to whole euros."""
        return format_amount(value, decimals=0)

    savings_columns = build_savings_columns()
    savings_rows = [
        build_savings_row("Income (€)", income, total_income, format_eur),
        build_savings_row("Expenses (€)", expenses, total_expenses, format_eur),
        build_savings_row("Net Savings (€)", net_savings, total_net_savings, format_eur),
        build_savings_row("Savings Rate (%)", savings_rate, total_savings_rate, lambda v: f"{v:.1f}"),
    ]
    savings_table = build_styled_data_table(savings_columns, savings_rows, HOME_ACCENT)
    card_note = _build_card_note(location, format_eur)

    liquid_assets, pension, credits, debts = db.fetch_net_worth_components(location)
    net_worth = liquid_assets + pension + credits - debts

    prev_liquid_assets, prev_pension, prev_credits, prev_debts = db.fetch_previous_year_end_net_worth_components(
        location
    )
    prev_net_worth = prev_liquid_assets + prev_pension + prev_credits - prev_debts

    logger.debug(f"Liquid assets per month:\n{liquid_assets}")
    logger.debug(f"Pension fund per month:\n{pension}")
    logger.debug(f"Credits per month:\n{credits}")
    logger.debug(f"Debts per month:\n{debts}")
    logger.debug(f"Net worth per month:\n{net_worth}")

    net_worth_rows = [
        build_net_worth_row("Liquid Assets (€)", prev_liquid_assets, liquid_assets, format_eur),
        build_net_worth_row("Pension Fund (€)", prev_pension, pension, format_eur),
        build_net_worth_row("Credits (€)", prev_credits, credits, format_eur),
        build_net_worth_row("Debts (€)", prev_debts, debts, format_eur),
        build_net_worth_row("Total (€)", prev_net_worth, net_worth, format_eur, bold=True),
    ]
    net_worth_table = build_styled_data_table(build_net_worth_columns(), net_worth_rows, HOME_ACCENT)

    summary_button = ft.Button(
        "Show Summary",
        icon=ft.Icons.BAR_CHART,
        color=HOME_ACCENT,
        on_click=lambda _: show_savings_summary(page),
    )
    pie_chart_button = ft.Button(
        "Show Pie Chart",
        icon=ft.Icons.BAR_CHART,
        color=HOME_ACCENT,
        on_click=lambda _: show_savings_pie(page),
    )
    net_worth_summary_button = ft.Button(
        "Show Summary",
        icon=ft.Icons.BAR_CHART,
        color=HOME_ACCENT,
        on_click=lambda _: show_net_worth_summary(page),
    )

    return ft.Column(
        controls=[
            page_title("Home"),
            ft.Container(height=10),
            section_title("Savings", color=HOME_ACCENT),
            savings_table,
            *([card_note] if card_note is not None else []),
            ft.Row([summary_button, pie_chart_button], alignment=ft.MainAxisAlignment.CENTER),
            ft.Container(height=20),
            section_title("Net Worth", color=HOME_ACCENT),
            net_worth_table,
            ft.Row([net_worth_summary_button], alignment=ft.MainAxisAlignment.CENTER),
        ],
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        expand=True,
        # both tables plus their buttons are about a laptop screen tall; scroll rather than clip
        # the last button on a shorter screen
        scroll=ft.ScrollMode.AUTO,
    )
