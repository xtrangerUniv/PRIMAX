from collections.abc import Callable

import flet as ft
from engine import formatear_moneda


def icon_box(
    icon_name: str,
    bg: str,
    color: str,
    size: int = 40,
    icon_size: int = 20,
) -> ft.Container:
    return ft.Container(
        width=size,
        height=size,
        border_radius=ft.BorderRadius.all(10),
        bgcolor=bg,
        alignment=ft.Alignment(0, 0),
        content=ft.Icon(icon_name, size=icon_size, color=color),
    )


def amount_pill(
    paid: float,
    total: float,
    is_owner: bool,
    dimmed: bool = False,
) -> ft.Control:
    if total <= 0.009 or dimmed:
        return ft.Text("·", size=12, weight=ft.FontWeight.W_600, color="#CBD5E1")

    pending = round(total - paid, 2)
    is_settled = is_owner or pending <= 0.009
    is_partial = (not is_owner) and (paid > 0.009) and (not is_settled)

    if is_settled:
        bg = "#ECFDF5"
        fg = "#15803D"
        ico = ft.Icons.CHECK_CIRCLE
        label = formatear_moneda(total)
    elif is_partial:
        bg = "#FFFBEB"
        fg = "#B45309"
        ico = ft.Icons.PIE_CHART
        label = f"{formatear_moneda(paid)}/{formatear_moneda(total)}"
    else:
        bg = "#FEF2F2"
        fg = "#B91C1C"
        ico = ft.Icons.ERROR
        label = formatear_moneda(total)

    return ft.Container(
        bgcolor=bg,
        border_radius=ft.BorderRadius.all(7),
        padding=ft.Padding.symmetric(horizontal=9, vertical=4),
        content=ft.Row(
            tight=True,
            spacing=4,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ico, size=14, color=fg),
                ft.Text(label, size=12, weight=ft.FontWeight.W_600, color=fg),
            ],
        ),
    )


def build_history_month_columns(
    months: list[dict],
    accounts: list[dict],
    only_debt: bool,
    slot_width: float,
    history_row_height: int,
    animation: ft.Animation,
    on_deposit_click: Callable[[dict], None],
) -> list[ft.Container]:
    columns = []
    for month in months:
        cells = [
            ft.Container(
                height=54,
                padding=ft.Padding.symmetric(horizontal=10),
                bgcolor="#F8FAFC",
                border=ft.Border(bottom=ft.BorderSide(1, "#E2E8F0")),
                alignment=ft.Alignment(1, 0),
                content=ft.Column(
                    spacing=1,
                    alignment=ft.MainAxisAlignment.CENTER,
                    horizontal_alignment=ft.CrossAxisAlignment.END,
                    controls=[
                        ft.Row(
                            tight=True,
                            spacing=4,
                            controls=[
                                ft.Text(
                                    month["label"],
                                    size=13,
                                    weight=ft.FontWeight.W_700,
                                    color="#0F172A" if month["is_current"] else "#334155",
                                ),
                                ft.Container(
                                    width=6,
                                    height=6,
                                    border_radius=ft.BorderRadius.all(3),
                                    bgcolor="#10B981",
                                    visible=month["is_current"],
                                ),
                            ],
                        ),
                        ft.Text(month["age"], size=10, color="#64748B"),
                    ],
                ),
            )
        ]

        for account in accounts:
            visible = account["is_visible"]
            record = account["records"][month["id"]]
            is_debt = (
                not account["is_owner"]
                and record["total"] - record["paid"] > 0.009
            )
            cell_content = amount_pill(
                record["paid"],
                record["total"],
                account["is_owner"],
                dimmed=only_debt and not is_debt,
            )
            payment_amount = record.get("payment", 0.0)
            if payment_amount > 0.009 and not (only_debt and not is_debt):
                payment_label = f"Abono {formatear_moneda(payment_amount)}"
                if record["total"] > 0.009:
                    cell_content = ft.Column(
                        tight=True,
                        spacing=2,
                        alignment=ft.MainAxisAlignment.CENTER,
                        horizontal_alignment=ft.CrossAxisAlignment.END,
                        controls=[
                            cell_content,
                            ft.Text(
                                payment_label,
                                size=9,
                                weight=ft.FontWeight.W_600,
                                color="#15803D",
                                tooltip="Ingreso PRIMAX registrado para esta placa",
                            ),
                        ],
                    )
                else:
                    cell_content = ft.Container(
                        bgcolor="#ECFDF5",
                        border_radius=ft.BorderRadius.all(7),
                        padding=ft.Padding.symmetric(horizontal=8, vertical=4),
                        content=ft.Row(
                            tight=True,
                            spacing=4,
                            controls=[
                                ft.Icon(ft.Icons.SOUTH_WEST, size=13, color="#15803D"),
                                ft.Text(
                                    formatear_moneda(payment_amount),
                                    size=11,
                                    weight=ft.FontWeight.W_700,
                                    color="#15803D",
                                ),
                            ],
                        ),
                    )
            cells.append(
                ft.Container(
                    height=history_row_height if visible else 0,
                    opacity=1.0 if visible else 0.0,
                    clip_behavior=ft.ClipBehavior.HARD_EDGE,
                    animate=animation,
                    animate_opacity=animation,
                    padding=ft.Padding.symmetric(horizontal=10),
                    border=ft.Border(bottom=ft.BorderSide(1 if visible else 0, "#F1F5F9")),
                    alignment=ft.Alignment(1, 0),
                    content=cell_content,
                )
            )

        has_deposit = month["deposit"] > 0.009
        deposit_tooltip = (
            " · ".join(
                f"{deposit.date_str}: {formatear_moneda(deposit.amount)}"
                for deposit in month["deposits_list"]
            )
            if has_deposit
            else "Sin depósito en este mes"
        )
        cells.append(
            ft.Container(
                height=56,
                padding=ft.Padding.symmetric(horizontal=10),
                bgcolor="#F8FAFC",
                border=ft.Border(top=ft.BorderSide(1, "#E2E8F0")),
                alignment=ft.Alignment(1, 0),
                content=ft.Column(
                    spacing=3,
                    alignment=ft.MainAxisAlignment.CENTER,
                    horizontal_alignment=ft.CrossAxisAlignment.END,
                    controls=[
                        ft.Text(
                            formatear_moneda(month["spent"]),
                            size=11,
                            weight=ft.FontWeight.W_700,
                            color="#0F172A",
                        ),
                        ft.Container(
                            tooltip=deposit_tooltip,
                            on_click=(
                                lambda e, month_obj=month: on_deposit_click(month_obj)
                            )
                            if has_deposit
                            else None,
                            border_radius=ft.BorderRadius.all(4),
                            padding=ft.Padding.symmetric(horizontal=4, vertical=1),
                            bgcolor="#ECFDF5" if has_deposit else "transparent",
                            content=ft.Row(
                                tight=True,
                                spacing=3,
                                controls=[
                                    ft.Icon(
                                        ft.Icons.IMAGE,
                                        size=12,
                                        color="#15803D",
                                        visible=has_deposit,
                                    ),
                                    ft.Text(
                                        formatear_moneda(month["deposit"]),
                                        size=11,
                                        weight=(
                                            ft.FontWeight.W_700
                                            if has_deposit
                                            else ft.FontWeight.W_600
                                        ),
                                        color="#15803D" if has_deposit else "#94A3B8",
                                    ),
                                ],
                            ),
                        ),
                    ],
                ),
            )
        )
        columns.append(
            ft.Container(
                width=slot_width,
                content=ft.Column(spacing=0, controls=cells),
            )
        )
    return columns


def build_modal_heading(
    title: str,
    subtitle: str,
    icon_name: str,
    on_close: Callable[[ft.ControlEvent], None],
    icon_bg: str = "#EFF6FF",
    icon_color: str = "#1D4ED8",
) -> ft.Row:
    return ft.Row(
        spacing=12,
        controls=[
            icon_box(icon_name, icon_bg, icon_color, size=44, icon_size=21),
            ft.Column(
                spacing=2,
                expand=True,
                controls=[
                    ft.Text(title, size=16, weight=ft.FontWeight.W_700, color="#0F172A"),
                    ft.Text(subtitle, size=11, color="#64748B"),
                ],
            ),
            ft.IconButton(
                icon=ft.Icons.CLOSE,
                icon_size=17,
                icon_color="#64748B",
                tooltip="Cerrar",
                on_click=on_close,
            ),
        ],
    )


def build_modal_surface(content: ft.Control, width: int, visible: bool) -> ft.Container:
    return ft.Container(
        visible=visible,
        expand=True,
        bgcolor="#990F172A",
        alignment=ft.Alignment(0, 0),
        padding=ft.Padding.all(20),
        content=ft.Container(
            width=width,
            bgcolor="#FFFFFF",
            border_radius=ft.BorderRadius.all(16),
            border=ft.Border.all(1, "#E2E8F0"),
            padding=ft.Padding.all(22),
            shadow=ft.BoxShadow(
                spread_radius=0,
                blur_radius=24,
                color="#260F172A",
                offset=ft.Offset(0, 10),
            ),
            content=content,
        ),
    )


def build_text_field(
    *,
    label: str | None = None,
    hint_text: str | None = None,
    value: str = "",
    on_change: Callable[[ft.ControlEvent], None] | None = None,
    on_submit: Callable[[ft.ControlEvent], None] | None = None,
    expand: bool | None = None,
    width: float | None = None,
) -> ft.TextField:
    return ft.TextField(
        width=width,
        label=label,
        hint_text=hint_text,
        value=value,
        on_change=on_change,
        on_submit=on_submit,
        expand=expand,
        text_size=13,
        color="#0F172A",
        cursor_color="#2563EB",
        filled=True,
        fill_color="#FFFFFF",
        focused_bgcolor="#FFFFFF",
        border={
            ft.ControlState.DEFAULT: ft.OutlineInputBorder(
                border_radius=ft.BorderRadius.all(10),
                side=ft.BorderSide(1, "#CBD5E1"),
            ),
            ft.ControlState.FOCUSED: ft.OutlineInputBorder(
                border_radius=ft.BorderRadius.all(10),
                side=ft.BorderSide(2, "#2563EB"),
            ),
            ft.ControlState.HOVERED: ft.OutlineInputBorder(
                border_radius=ft.BorderRadius.all(10),
                side=ft.BorderSide(1, "#94A3B8"),
            ),
        },
        content_padding=ft.Padding.symmetric(horizontal=12, vertical=10),
        label_style=ft.TextStyle(size=11, color="#64748B"),
        hint_style=ft.TextStyle(size=12, color="#94A3B8"),
    )


def build_primax_card(card_balance: float, total_deposited: float) -> ft.Container:
    return ft.Container(
        expand=True,
        height=154,
        border_radius=ft.BorderRadius.all(12),
        padding=ft.Padding.all(18),
        border=ft.Border.all(1, "#334155"),
        gradient=ft.LinearGradient(
            begin=ft.Alignment(-1, -1),
            end=ft.Alignment(1, 1),
            colors=["#1E293B", "#0F172A"],
        ),
        shadow=ft.BoxShadow(
            spread_radius=0,
            blur_radius=12,
            color="#1F0F172A",
            offset=ft.Offset(0, 4),
        ),
        content=ft.Column(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Row(
                            spacing=8,
                            controls=[
                                ft.Container(
                                    width=28,
                                    height=20,
                                    border_radius=ft.BorderRadius.all(4),
                                    bgcolor="#1FFFFFFF",
                                    border=ft.Border.all(1, "#38FFFFFF"),
                                    alignment=ft.Alignment(0, 0),
                                    content=ft.Icon(ft.Icons.MEMORY, size=15, color="#CBD5E1"),
                                ),
                                ft.Text(
                                    "SALDO A FAVOR",
                                    size=11,
                                    weight=ft.FontWeight.W_700,
                                    color="#E2E8F0",
                                ),
                            ],
                        ),
                        ft.Icon(ft.Icons.CONTACTLESS, size=20, color="#94A3B8"),
                    ],
                ),
                ft.Text(
                    formatear_moneda(card_balance),
                    size=32,
                    weight=ft.FontWeight.W_800,
                    color="#34D399",
                ),
                ft.Container(
                    padding=ft.Padding.only(top=6),
                    border=ft.Border(top=ft.BorderSide(1, "#14FFFFFF")),
                    content=ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Text("•••• 5939", size=11, color="#94A3B8"),
                            ft.Row(
                                spacing=4,
                                controls=[
                                    ft.Icon(ft.Icons.SOUTH_WEST, size=14, color="#34D399"),
                                    ft.Text(
                                        formatear_moneda(total_deposited),
                                        size=12,
                                        weight=ft.FontWeight.W_600,
                                        color="#CBD5E1",
                                    ),
                                ],
                            ),
                        ],
                    ),
                ),
            ],
        ),
    )


def build_kpi_card(
    icon_name: str,
    icon_bg: str,
    icon_color: str,
    badge_text: str,
    badge_bg: str,
    badge_color: str,
    title: str,
    value_text: str,
    value_color: str,
    subtitle: str,
) -> ft.Container:
    return ft.Container(
        expand=True,
        height=154,
        bgcolor="#FFFFFF",
        border_radius=ft.BorderRadius.all(12),
        border=ft.Border.all(1, "#E2E8F0"),
        padding=ft.Padding.all(18),
        shadow=ft.BoxShadow(
            spread_radius=0,
            blur_radius=4,
            color="#0A0F172A",
            offset=ft.Offset(0, 1),
        ),
        content=ft.Column(
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        icon_box(icon_name, icon_bg, icon_color, size=38, icon_size=20),
                        ft.Container(
                            bgcolor=badge_bg,
                            border_radius=ft.BorderRadius.all(6),
                            padding=ft.Padding.symmetric(horizontal=8, vertical=3),
                            content=ft.Text(
                                badge_text,
                                size=11,
                                weight=ft.FontWeight.W_700,
                                color=badge_color,
                            ),
                        ),
                    ],
                ),
                ft.Column(
                    spacing=2,
                    controls=[
                        ft.Text(title, size=12, weight=ft.FontWeight.W_600, color="#64748B"),
                        ft.Text(
                            value_text,
                            size=26,
                            weight=ft.FontWeight.W_800,
                            color=value_color,
                        ),
                        ft.Text(
                            subtitle,
                            size=11,
                            color="#64748B",
                            max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                    ],
                ),
            ],
        ),
    )


def build_vehicle_quota_card(item: dict, card_balance: float) -> ft.Container:
    vehicle_icon = ft.Icons.LOCAL_SHIPPING if item["is_owner"] else ft.Icons.DIRECTIONS_CAR
    return ft.Container(
        expand=True,
        bgcolor="#F8FAFC",
        border_radius=ft.BorderRadius.all(10),
        border=ft.Border.all(1, "#E2E8F0"),
        padding=ft.Padding.all(14),
        content=ft.Column(
            spacing=10,
            controls=[
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Row(
                            spacing=10,
                            controls=[
                                icon_box(vehicle_icon, "#FFFFFF", "#0F172A", size=36, icon_size=19),
                                ft.Column(
                                    spacing=1,
                                    controls=[
                                        ft.Text(
                                            item["name"],
                                            size=13,
                                            weight=ft.FontWeight.W_700,
                                            color="#0F172A",
                                        ),
                                        ft.Text(item["plate"], size=11, color="#64748B"),
                                    ],
                                ),
                            ],
                        ),
                        ft.Column(
                            spacing=1,
                            horizontal_alignment=ft.CrossAxisAlignment.END,
                            controls=[
                                ft.Text(
                                    (
                                        formatear_moneda(item["free"])
                                        if item["quota"] > 0
                                        else "—"
                                    ),
                                    size=17,
                                    weight=ft.FontWeight.W_800,
                                    color="#0F172A",
                                ),
                                ft.Text(
                                    (
                                        f"de {formatear_moneda(item['quota'])}"
                                        if item["quota"] > 0
                                        else "Cupo no configurado"
                                    ),
                                    size=11,
                                    color="#64748B",
                                ),
                            ],
                        ),
                    ],
                ),
                ft.ProgressBar(
                    value=item["pct"] / 100.0,
                    bar_height=6,
                    color="#0F172A",
                    bgcolor="#E2E8F0",
                    border_radius=ft.BorderRadius.all(4),
                ),
                ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Text(
                            f"Gastado {formatear_moneda(item['used'])}",
                            size=11,
                            color="#64748B",
                        ),
                        ft.Row(
                            spacing=3,
                            visible=item["limited"],
                            controls=[
                                ft.Icon(ft.Icons.LOCK, size=13, color="#B45309"),
                                ft.Text(
                                    f"Hoy máx. {formatear_moneda(card_balance)}",
                                    size=11,
                                    weight=ft.FontWeight.W_600,
                                    color="#B45309",
                                ),
                            ],
                        ),
                    ],
                ),
            ],
        ),
    )