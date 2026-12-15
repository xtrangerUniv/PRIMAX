import sys
from datetime import datetime
from pathlib import Path
import flet as ft
from config import (
    SAMPLE_CONSUMOS_XLSX,
    SAMPLE_DEPOSITOS_XLSX,
    guardar_carpeta_nube,
    obtener_carpeta_nube,
)
from engine import (
    calcular_corte_historial,
    construir_modelo_vista,
    formatear_moneda,
)
from excel_io import crear_excels_ejemplo_si_no_existen, importar_archivo_excel
from models import AccountConfig, CardDeposit, FlotaState
from storage import cargar_estado, comprimir_comprobante_jpg, guardar_estado_atomico
from ui_components import (
    amount_pill,
    build_kpi_card,
    build_history_month_columns,
    build_modal_heading,
    build_modal_surface,
    build_primax_card,
    build_text_field,
    build_vehicle_quota_card,
    icon_box,
)


def inicializar_datos_aplicacion(cloud_dir: Path) -> tuple[FlotaState, str | None]:
    crear_excels_ejemplo_si_no_existen(SAMPLE_CONSUMOS_XLSX, SAMPLE_DEPOSITOS_XLSX)
    estado = cargar_estado(cloud_dir)
    if estado is None:
        estado = FlotaState(
            accounts={
                "MBH6209": AccountConfig(plate="MBH6209", alias="SKC", monthly_quota=270.0, is_owner=True),
                "MDB4477": AccountConfig(plate="MDB4477", alias="Tito", monthly_quota=200.0, is_owner=False),
                "GTJ1848": AccountConfig(plate="GTJ1848", alias="Karen", monthly_quota=0.0, is_owner=False),
                "GSO4448": AccountConfig(plate="GSO4448", alias="Mafer Ant.", monthly_quota=0.0, is_owner=False),
                "TARJETA": AccountConfig(plate="TARJETA", alias="Tarjeta", monthly_quota=0.0, is_owner=True),
            }
        )
        estado, _ = importar_archivo_excel(SAMPLE_CONSUMOS_XLSX, estado)
        estado, _ = importar_archivo_excel(SAMPLE_DEPOSITOS_XLSX, estado)
        guardar_estado_atomico(cloud_dir, estado)

    error_inicio = None
    if len(sys.argv) > 1:
        ruta_arg = Path(sys.argv[1])
        if ruta_arg.exists():
            try:
                estado, _ = importar_archivo_excel(ruta_arg, estado)
                guardar_estado_atomico(cloud_dir, estado)
            except Exception as exc:
                error_inicio = str(exc)

    return estado, error_inicio


@ft.component
def App():
    page = ft.context.page

    file_picker = ft.use_memo(lambda: ft.FilePicker(), dependencies=[])

    def register_file_picker():
        page.services.append(file_picker)
        return lambda: page.services.remove(file_picker)

    ft.use_effect(register_file_picker, dependencies=[])
    viewport_size, set_viewport_size = ft.use_state((page.width, page.height))

    def handle_page_resize(_e: ft.PageResizeEvent):
        set_viewport_size((page.width, page.height))

    def register_page_resize_handler():
        previous_handler = page.on_resize
        page.on_resize = handle_page_resize
        return lambda: setattr(page, "on_resize", previous_handler)

    ft.use_effect(register_page_resize_handler, dependencies=[])

    cloud_dir, set_cloud_dir = ft.use_state(obtener_carpeta_nube)
    cloud_path_input, set_cloud_path_input = ft.use_state(str(cloud_dir))
    cloud_picker_error, set_cloud_picker_error = ft.use_state(None)
    cloud_path_modal_open, set_cloud_path_modal_open = ft.use_state(False)
    initial_bundle = ft.use_memo(lambda: inicializar_datos_aplicacion(cloud_dir), dependencies=[])
    flota_state, set_flota_state = ft.use_state(initial_bundle[0])
    error_message, set_error_message = ft.use_state(initial_bundle[1])
    status_banner, set_status_banner = ft.use_state(None)

    only_debt, set_only_debt = ft.use_state(False)
    drop_overlay_open, set_drop_overlay_open = ft.use_state(False)
    drop_path_input, set_drop_path_input = ft.use_state("")

    deposit_modal_open, set_deposit_modal_open = ft.use_state(False)
    dep_date_val, set_dep_date_val = ft.use_state(datetime.now().strftime("%Y-%m-%d"))
    dep_amount_val, set_dep_amount_val = ft.use_state("")
    dep_note_val, set_dep_note_val = ft.use_state("")
    dep_photo_src, set_dep_photo_src = ft.use_state("")

    edit_plate, set_edit_plate = ft.use_state(None)
    edit_alias_val, set_edit_alias_val = ft.use_state("")
    edit_quota_val, set_edit_quota_val = ft.use_state("")
    edit_owner_val, set_edit_owner_val = ft.use_state(False)

    preview_month_data, set_preview_month_data = ft.use_state(None)
    viewer_ref = ft.Ref[ft.InteractiveViewer]()
    zoom_percent, set_zoom_percent = ft.use_state(100)

    model = ft.use_memo(lambda: construir_modelo_vista(flota_state), dependencies=[flota_state])
    months_len = len(model["months"])
    window_size = max(1, model["window_size"])
    min_end_idx = window_size - 1
    max_end_idx = max(0, months_len - 1)
    container_max_width = 1180 if window_size > 3 else 880
    grouped_col_width = 122 if months_len > window_size else 0
    zoom_factor = zoom_percent / 100
    viewport_page_width, viewport_page_height = viewport_size
    dashboard_width = min(container_max_width, viewport_page_width or container_max_width)
    dashboard_height = (viewport_page_height or 840) / zoom_factor

    end_idx, set_end_idx = ft.use_state(max_end_idx)
    drag_px, set_drag_px = ft.use_state(0.0)
    is_dragging, set_is_dragging = ft.use_state(False)

    ft.use_effect(
        lambda: set_end_idx(max(min_end_idx, min(max_end_idx, max_end_idx))),
        dependencies=[months_len, window_size],
    )

    clamped_end = max(min_end_idx, min(max_end_idx, end_idx))
    base_start = max(0, clamped_end - window_size + 1)

    viewport_width = max(
        float(window_size),
        dashboard_width
        - 48
        - 142
        - grouped_col_width
        - 146,
    )
    slot_width = viewport_width / window_size
    min_translate = -max(0, months_len - window_size) * slot_width
    max_translate = 0.0

    raw_translate = -base_start * slot_width + drag_px
    clamped_translate = max(min_translate, min(max_translate, raw_translate))

    live_start = max(0, min(max(0, months_len - window_size), int(round(-clamped_translate / slot_width))))
    live_end = min(max_end_idx, live_start + window_size - 1)

    corte = ft.use_memo(
        lambda: calcular_corte_historial(model, live_start, live_end, only_debt),
        dependencies=[model, live_start, live_end, only_debt],
    )

    def procesar_ruta_excel(ruta_str: str):
        limpia = ruta_str.strip().strip('"').strip("'")
        if not limpia:
            return
        try:
            nuevo_estado, conteo = importar_archivo_excel(Path(limpia), flota_state)
            guardar_estado_atomico(cloud_dir, nuevo_estado)
            set_flota_state(
                FlotaState(
                    accounts=dict(nuevo_estado.accounts),
                    consumptions=list(nuevo_estado.consumptions),
                    payments=list(nuevo_estado.payments),
                    deposits=list(nuevo_estado.deposits),
                )
            )
            set_drop_overlay_open(False)
            set_drop_path_input("")
            set_status_banner(
                f"Actualizado: +{conteo['consumos']} consumos, +{conteo['pagos']} pagos, +{conteo['depositos']} depósitos"
            )
        except Exception as exc:
            set_drop_overlay_open(False)
            set_error_message(str(exc))

    async def handle_pick_excel(e):
        try:
            files = await file_picker.pick_files(
                allow_multiple=False,
                allowed_extensions=["xlsx", "xlsm", "csv"],
            )
        except Exception as exc:
            set_error_message(f"No se pudo abrir el selector de archivos: {exc}")
            return
        if files and files[0].path:
            procesar_ruta_excel(files[0].path)

    async def handle_pick_cloud_folder(e):
        try:
            carpeta = await file_picker.get_directory_path(
                dialog_title="Seleccionar carpeta sincronizada en la nube"
            )
        except Exception as exc:
            set_cloud_path_input(str(cloud_dir))
            set_cloud_picker_error(
                f"No se pudo abrir el selector. Ingresa la ruta manualmente. Detalle: {exc}"
            )
            set_cloud_path_modal_open(True)
            return
        if carpeta:
            try:
                nueva = guardar_carpeta_nube(carpeta)
                guardar_estado_atomico(nueva, flota_state)
                set_cloud_dir(nueva)
                set_status_banner(f"Respaldo sincronizado en: {nueva}")
            except Exception as exc:
                set_error_message(f"No se pudo configurar la carpeta de respaldo: {exc}")

    async def handle_pick_receipt_photo(e):
        try:
            files = await file_picker.pick_files(
                allow_multiple=False,
                allowed_extensions=["jpg", "jpeg", "png", "webp"],
            )
        except Exception as exc:
            set_error_message(f"No se pudo abrir el selector de imágenes: {exc}")
            return
        if files and files[0].path:
            set_dep_photo_src(files[0].path)

    def guardar_ruta_carpeta_nube(e):
        ruta = cloud_path_input.strip()
        if not ruta:
            set_error_message("Ingresa una ruta para la carpeta de respaldo.")
            return
        try:
            nueva = guardar_carpeta_nube(ruta)
            guardar_estado_atomico(nueva, flota_state)
            set_cloud_dir(nueva)
            set_cloud_path_modal_open(False)
            set_cloud_picker_error(None)
            set_status_banner(f"Respaldo sincronizado en: {nueva}")
        except Exception as exc:
            set_error_message(f"No se pudo configurar la carpeta de respaldo: {exc}")

    def handle_save_deposit(e):
        try:
            monto = float(dep_amount_val.replace(",", "."))
            if monto <= 0:
                raise ValueError("El monto del depósito debe ser mayor a cero.")
            dt = datetime.strptime(dep_date_val.strip(), "%Y-%m-%d")
            month_key = dt.strftime("%Y-%m")
            dep_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            rel_photo = ""
            if dep_photo_src:
                rel_photo = comprimir_comprobante_jpg(dep_photo_src, cloud_dir, dep_id)

            nuevo_dep = CardDeposit(
                deposit_id=dep_id,
                date_str=dt.strftime("%Y-%m-%d"),
                month_key=month_key,
                amount=round(monto, 2),
                receipt_rel_path=rel_photo,
                note=dep_note_val.strip(),
            )
            nuevo_estado = FlotaState(
                accounts=dict(flota_state.accounts),
                consumptions=list(flota_state.consumptions),
                payments=list(flota_state.payments),
                deposits=[*flota_state.deposits, nuevo_dep],
            )
            guardar_estado_atomico(cloud_dir, nuevo_estado)
            set_flota_state(nuevo_estado)
            set_deposit_modal_open(False)
            set_dep_amount_val("")
            set_dep_note_val("")
            set_dep_photo_src("")
            set_status_banner(f"Depósito de {formatear_moneda(monto)} guardado en nube")
        except Exception as exc:
            set_error_message(str(exc))

    def get_dashboard_viewer() -> ft.InteractiveViewer:
        if viewer_ref.current is None:
            raise RuntimeError("El panel todavía no está listo para aplicar el zoom.")
        return viewer_ref.current

    async def zoom_dashboard_in(e):
        viewer = get_dashboard_viewer()
        await viewer.zoom(1.1)
        set_zoom_percent(round(await viewer.get_scale() * 100))

    async def zoom_dashboard_out(e):
        viewer = get_dashboard_viewer()
        await viewer.zoom(1 / 1.1)
        set_zoom_percent(round(await viewer.get_scale() * 100))

    async def reset_dashboard_zoom(e):
        viewer = get_dashboard_viewer()
        await viewer.reset(animation_duration=180)
        set_zoom_percent(100)

    def abrir_editor_cuenta(acc: dict):
        set_edit_plate(acc["plate"])
        set_edit_alias_val(acc["alias"])
        set_edit_quota_val(str(acc["quota"]) if acc["quota"] > 0 else "")
        set_edit_owner_val(acc["is_owner"])

    def guardar_editor_cuenta(e):
        if not edit_plate:
            return
        try:
            quota_num = float(edit_quota_val.replace(",", ".")) if edit_quota_val.strip() else 0.0
            if quota_num < 0:
                raise ValueError("El cupo mensual no puede ser negativo.")
            nuevas_cuentas = dict(flota_state.accounts)
            nuevas_cuentas[edit_plate] = AccountConfig(
                plate=edit_plate,
                alias=edit_alias_val.strip(),
                monthly_quota=round(quota_num, 2),
                is_owner=edit_owner_val,
            )
            nuevo_estado = FlotaState(
                accounts=nuevas_cuentas,
                consumptions=list(flota_state.consumptions),
                payments=list(flota_state.payments),
                deposits=list(flota_state.deposits),
            )
            guardar_estado_atomico(cloud_dir, nuevo_estado)
            set_flota_state(nuevo_estado)
            set_edit_plate(None)
            set_status_banner(f"Cuenta {edit_plate} actualizada")
        except Exception as exc:
            set_error_message(str(exc))

    def on_drag_start(e: ft.DragStartEvent):
        set_is_dragging(True)

    def on_drag_update(e: ft.DragUpdateEvent):
        if e.primary_delta is not None:
            set_drag_px(lambda prev: prev + e.primary_delta)

    def on_drag_end(e: ft.DragEndEvent):
        set_is_dragging(False)
        set_end_idx(live_end)
        set_drag_px(0.0)

    def on_drag_cancel(_e: ft.ControlEvent):
        set_is_dragging(False)
        set_drag_px(0.0)

    quota_rows_controls = []
    for row_items in model["quota_rows"]:
        quota_rows_controls.append(
            ft.Row(
                spacing=12,
                controls=[
                    build_vehicle_quota_card(item, model["card_balance"])
                    for item in row_items
                ],
            )
        )

    visible_count = sum(1 for account in corte["accounts"] if account["is_visible"])
    quota_height = (
        72 + len(quota_rows_controls) * 104 + max(0, len(quota_rows_controls) - 1) * 12
        if quota_rows_controls
        else 0
    )
    visible_control_count = (
        3
        + int(status_banner is not None)
        + int(bool(quota_rows_controls))
    )
    fixed_dashboard_height = (
        48
        + 48
        + (44 if status_banner is not None else 0)
        + 154
        + quota_height
        + 56
        + 46
        + max(0, visible_control_count - 1) * 18
    )
    available_table_height = dashboard_height - fixed_dashboard_height
    history_row_height = 62
    if visible_count and available_table_height > 54 + 56 + visible_count * history_row_height:
        history_row_height = int((available_table_height - 54 - 56) / visible_count)
    total_table_height = 54 + visible_count * history_row_height + 56

    anim_cfg = ft.use_memo(
        lambda: ft.Animation(260, ft.AnimationCurve.EASE_IN_OUT),
        dependencies=[],
    )

    left_account_cells = [
        ft.Container(
            height=54,
            padding=ft.Padding.symmetric(horizontal=16),
            bgcolor="#F8FAFC",
            border=ft.Border(bottom=ft.BorderSide(1, "#E2E8F0")),
            alignment=ft.Alignment(-1, 0),
            content=ft.Text(
                "CUENTA",
                size=11,
                weight=ft.FontWeight.W_700,
                color="#64748B",
            ),
        )
    ]

    for acc in corte["accounts"]:
        vis = acc["is_visible"]
        left_account_cells.append(
            ft.Container(
                height=history_row_height if vis else 0,
                opacity=1.0 if vis else 0.0,
                clip_behavior=ft.ClipBehavior.HARD_EDGE,
                animate=anim_cfg,
                animate_opacity=anim_cfg,
                padding=ft.Padding.symmetric(horizontal=16),
                border=ft.Border(bottom=ft.BorderSide(1 if vis else 0, "#F1F5F9")),
                alignment=ft.Alignment(-1, 0),
                ink=True,
                tooltip="Clic para editar nombre y cupo mensual",
                on_click=lambda e, a=acc: abrir_editor_cuenta(a),
                content=ft.Row(
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    controls=[
                        ft.Column(
                            spacing=1,
                            alignment=ft.MainAxisAlignment.CENTER,
                            controls=[
                                ft.Text(
                                    acc["name"],
                                    size=13,
                                    weight=ft.FontWeight.W_700,
                                    color="#0F172A",
                                    max_lines=1,
                                    overflow=ft.TextOverflow.ELLIPSIS,
                                ),
                                ft.Text(acc["plate"], size=11, color="#64748B"),
                            ],
                        ),
                        ft.Icon(ft.Icons.EDIT, size=13, color="#CBD5E1"),
                    ],
                ),
            )
        )

    left_account_cells.append(
        ft.Container(
            height=56,
            padding=ft.Padding.symmetric(horizontal=16),
            bgcolor="#F8FAFC",
            border=ft.Border(top=ft.BorderSide(1, "#E2E8F0")),
            alignment=ft.Alignment(-1, 0),
            content=ft.Column(
                spacing=3,
                alignment=ft.MainAxisAlignment.CENTER,
                controls=[
                    ft.Row(
                        spacing=4,
                        controls=[
                            ft.Icon(ft.Icons.LOCAL_GAS_STATION, size=14, color="#0F172A"),
                            ft.Text("Gastado", size=11, weight=ft.FontWeight.W_700, color="#0F172A"),
                        ],
                    ),
                    ft.Row(
                        spacing=4,
                        controls=[
                            ft.Icon(ft.Icons.SOUTH_WEST, size=14, color="#15803D"),
                            ft.Text("Depósito", size=11, weight=ft.FontWeight.W_600, color="#15803D"),
                        ],
                    ),
                ],
            ),
        )
    )

    grouped_prev_cells = [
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
                            ft.Container(
                                bgcolor="#E2E8F0",
                                border_radius=ft.BorderRadius.all(4),
                                padding=ft.Padding.symmetric(horizontal=4, vertical=1),
                                content=ft.Icon(ft.Icons.MORE_HORIZ, size=13, color="#334155"),
                            ),
                            ft.Text(
                                (
                                    f"Antes de {corte['first_visible_label']}"
                                    if corte["has_earlier"]
                                    else "Inicio del historial"
                                ),
                                size=11,
                                weight=ft.FontWeight.W_700,
                                color="#334155",
                            ),
                        ],
                    ),
                    ft.Text(
                        "Sin meses anteriores" if not corte["has_earlier"] else "Saldo acumulado",
                        size=10,
                        color="#64748B",
                    ),
                ],
            ),
        )
    ]

    for acc in corte["accounts"]:
        vis = acc["is_visible"]
        grouped_prev_cells.append(
            ft.Container(
                height=history_row_height if vis else 0,
                opacity=1.0 if vis else 0.0,
                clip_behavior=ft.ClipBehavior.HARD_EDGE,
                animate=anim_cfg,
                animate_opacity=anim_cfg,
                padding=ft.Padding.symmetric(horizontal=10),
                border=ft.Border(bottom=ft.BorderSide(1 if vis else 0, "#F1F5F9")),
                alignment=ft.Alignment(1, 0),
                content=amount_pill(
                    acc["prev_paid"],
                    acc["prev_total"],
                    acc["is_owner"],
                    dimmed=only_debt,
                ),
            )
        )

    grouped_prev_cells.append(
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
                        formatear_moneda(corte["prev_spent"]),
                        size=11,
                        weight=ft.FontWeight.W_700,
                        color="#475569",
                    ),
                    ft.Text(
                        formatear_moneda(corte["prev_deposit"]),
                        size=11,
                        weight=ft.FontWeight.W_600,
                        color="#15803D" if corte["prev_deposit"] > 0 else "#94A3B8",
                    ),
                ],
            ),
        )
    )

    month_columns_controls = ft.use_memo(
        lambda: build_history_month_columns(
            model["months"],
            corte["accounts"],
            only_debt,
            slot_width,
            history_row_height,
            anim_cfg,
            set_preview_month_data,
        ),
        dependencies=[corte, only_debt, slot_width],
    )

    balance_cells = [
        ft.Container(
            height=54,
            padding=ft.Padding.symmetric(horizontal=16),
            bgcolor="#F8FAFC",
            border=ft.Border(bottom=ft.BorderSide(1, "#E2E8F0")),
            alignment=ft.Alignment(1, 0),
            content=ft.Column(
                spacing=1,
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.END,
                controls=[
                    ft.Text(
                        "BALANCE",
                        size=11,
                        weight=ft.FontWeight.W_700,
                        color="#0F172A",
                    ),
                    ft.Text(f"Hasta {corte['cutoff_label']}", size=10, color="#64748B"),
                ],
            ),
        )
    ]

    for acc in corte["accounts"]:
        vis = acc["is_visible"]
        if acc["is_owner"]:
            bal_widget = ft.Container(
                bgcolor="#ECFDF5",
                border_radius=ft.BorderRadius.all(6),
                padding=ft.Padding.symmetric(horizontal=8, vertical=3),
                content=ft.Row(
                    tight=True,
                    spacing=4,
                    controls=[
                        ft.Icon(ft.Icons.CHECK_CIRCLE, size=13, color="#15803D"),
                        ft.Text(
                            formatear_moneda(acc["bal_total"]),
                            size=12,
                            weight=ft.FontWeight.W_700,
                            color="#15803D",
                        ),
                    ],
                ),
            )
        else:
            pills = [
                ft.Container(
                    bgcolor="#ECFDF5",
                    border_radius=ft.BorderRadius.all(5),
                    padding=ft.Padding.symmetric(horizontal=7, vertical=2),
                    content=ft.Row(
                        tight=True,
                        spacing=3,
                        controls=[
                            ft.Icon(ft.Icons.CHECK_CIRCLE, size=12, color="#15803D"),
                            ft.Text(
                                formatear_moneda(acc["bal_paid"]),
                                size=11,
                                weight=ft.FontWeight.W_700,
                                color="#15803D",
                            ),
                        ],
                    ),
                )
            ]
            if acc["bal_debt"] > 0.009:
                pills.append(
                    ft.Container(
                        bgcolor="#FEF2F2",
                        border_radius=ft.BorderRadius.all(5),
                        padding=ft.Padding.symmetric(horizontal=7, vertical=2),
                        content=ft.Row(
                            tight=True,
                            spacing=3,
                            controls=[
                                ft.Icon(ft.Icons.ERROR, size=12, color="#B91C1C"),
                                ft.Text(
                                    formatear_moneda(acc["bal_debt"]),
                                    size=11,
                                    weight=ft.FontWeight.W_700,
                                    color="#B91C1C",
                                ),
                            ],
                        ),
                    )
                )
            bal_widget = ft.Column(
                spacing=3,
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.END,
                controls=pills,
            )

        balance_cells.append(
            ft.Container(
                height=history_row_height if vis else 0,
                opacity=1.0 if vis else 0.0,
                clip_behavior=ft.ClipBehavior.HARD_EDGE,
                animate=anim_cfg,
                animate_opacity=anim_cfg,
                padding=ft.Padding.symmetric(horizontal=16),
                border=ft.Border(bottom=ft.BorderSide(1 if vis else 0, "#F1F5F9")),
                alignment=ft.Alignment(1, 0),
                content=bal_widget,
            )
        )

    balance_cells.append(
        ft.Container(
            height=56,
            padding=ft.Padding.symmetric(horizontal=16),
            bgcolor="#F8FAFC",
            border=ft.Border(top=ft.BorderSide(1, "#E2E8F0")),
            alignment=ft.Alignment(1, 0),
            content=ft.Column(
                spacing=3,
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.END,
                controls=[
                    ft.Text(
                        formatear_moneda(corte["bal_spent"]),
                        size=11,
                        weight=ft.FontWeight.W_700,
                        color="#0F172A",
                    ),
                    ft.Text(
                        formatear_moneda(corte["bal_deposit"]),
                        size=11,
                        weight=ft.FontWeight.W_700,
                        color="#15803D",
                    ),
                ],
            ),
        )
    )

    main_dashboard = ft.InteractiveViewer(
        ref=viewer_ref,
        expand=True,
        pan_enabled=False,
        scale_enabled=False,
        constrained=False,
        min_scale=0.5,
        max_scale=1.4,
        boundary_margin=ft.Margin.all(2000),
        alignment=ft.Alignment(0, -1),
        content=ft.Container(
            width=dashboard_width,
            height=dashboard_height,
            bgcolor="#F4F6F8",
            alignment=ft.Alignment(0, 0),
            padding=ft.Padding.all(24),
            animate=anim_cfg,
            content=ft.Column(
                expand=True,
                scroll=ft.ScrollMode.HIDDEN,
                spacing=18,
                controls=[
                    ft.Row(
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        controls=[
                            ft.Row(
                                spacing=12,
                                controls=[
                                    icon_box(ft.Icons.LOCAL_GAS_STATION, "#0F172A", "#FFFFFF", size=40, icon_size=21),
                                    ft.Column(
                                        spacing=1,
                                        controls=[
                                            ft.Text("PRIMAX Flota", size=16, weight=ft.FontWeight.W_800, color="#0F172A"),
                                            ft.Text(
                                                f"SKC Ingeniería · {model['header_period']}",
                                                size=12,
                                                color="#64748B",
                                            ),
                                        ],
                                    ),
                                ],
                            ),
                            ft.Row(
                                spacing=8,
                                controls=[
                                    ft.OutlinedButton(
                                        "Importar",
                                        icon=ft.Icons.UPLOAD_FILE,
                                        on_click=lambda e: set_drop_overlay_open(True),
                                        style=ft.ButtonStyle(
                                            color="#334155",
                                            bgcolor="#FFFFFF",
                                            side=ft.BorderSide(1, "#CBD5E1"),
                                            shape=ft.RoundedRectangleBorder(radius=9),
                                        ),
                                    ),
                                    ft.Button(
                                        "Depósito",
                                        icon=ft.Icons.ADD_CARD,
                                        on_click=lambda e: set_deposit_modal_open(True),
                                        style=ft.ButtonStyle(
                                            bgcolor="#0F172A",
                                            color="#FFFFFF",
                                            shape=ft.RoundedRectangleBorder(radius=9),
                                        ),
                                    ),
                                    ft.IconButton(
                                        icon=ft.Icons.CLOUD_SYNC,
                                        icon_size=19,
                                        icon_color="#334155",
                                        tooltip=f"Carpeta nube: {cloud_dir}",
                                        on_click=handle_pick_cloud_folder,
                                        style=ft.ButtonStyle(
                                            bgcolor="#FFFFFF",
                                            side=ft.BorderSide(1, "#CBD5E1"),
                                            shape=ft.RoundedRectangleBorder(radius=9),
                                        ),
                                    ),
                                ],
                            ),
                        ],
                    ),
                    ft.Container(
                        visible=status_banner is not None,
                        bgcolor="#ECFDF5",
                        border=ft.Border.all(1, "#BBF7D0"),
                        border_radius=ft.BorderRadius.all(10),
                        padding=ft.Padding.symmetric(horizontal=14, vertical=8),
                        content=ft.Row(
                            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                            controls=[
                                ft.Row(
                                    spacing=8,
                                    controls=[
                                        ft.Icon(ft.Icons.CLOUD_DONE, size=18, color="#15803D"),
                                        ft.Text(status_banner or "", size=12, weight=ft.FontWeight.W_600, color="#14532D"),
                                    ],
                                ),
                                ft.IconButton(
                                    icon=ft.Icons.CLOSE,
                                    icon_size=16,
                                    icon_color="#15803D",
                                    on_click=lambda e: set_status_banner(None),
                                ),
                            ],
                        ),
                    ),
                    ft.Row(
                        spacing=14,
                        controls=[
                            ft.Container(
                                expand=5,
                                content=build_primax_card(model["card_balance"], model["total_deposited"]),
                            ),
                            ft.Container(
                                expand=3,
                                content=build_kpi_card(
                                    icon_name=ft.Icons.SAVINGS,
                                    icon_bg="#FEF3C7",
                                    icon_color="#B45309",
                                    badge_text=model["current_month_short"],
                                    badge_bg="#F1F5F9",
                                    badge_color="#475569",
                                    title="Falta depositar",
                                    value_text=formatear_moneda(model["deposit_needed"]),
                                    value_color="#0F172A",
                                    subtitle=f"{formatear_moneda(model['card_balance'])} − {formatear_moneda(model['remaining_quotas'])} cupo",
                                ),
                            ),
                            ft.Container(
                                expand=3,
                                content=build_kpi_card(
                                    icon_name=ft.Icons.REQUEST_QUOTE,
                                    icon_bg="#FEE2E2",
                                    icon_color="#B91C1C",
                                    badge_text=f"{model['debtors_count']} cuentas",
                                    badge_bg="#FEF2F2",
                                    badge_color="#B91C1C",
                                    title="Por cobrar",
                                    value_text=formatear_moneda(model["total_receivable"]),
                                    value_color="#B91C1C",
                                    subtitle=model["debtors_text"],
                                ),
                            ),
                        ],
                    ),
                    ft.Container(
                        visible=len(quota_rows_controls) > 0,
                        bgcolor="#FFFFFF",
                        border_radius=ft.BorderRadius.all(12),
                        border=ft.Border.all(1, "#E2E8F0"),
                        padding=ft.Padding.all(18),
                        content=ft.Column(
                            spacing=12,
                            controls=[
                                ft.Row(
                                    spacing=8,
                                    controls=[
                                        ft.Icon(ft.Icons.SPEED, size=20, color="#0F172A"),
                                        ft.Text(
                                            f"Cupos disponibles · {model['current_month_short']}",
                                            size=14,
                                            weight=ft.FontWeight.W_700,
                                            color="#0F172A",
                                        ),
                                    ],
                                ),
                                *quota_rows_controls,
                            ],
                        ),
                    ),
                    ft.Container(
                        bgcolor="#FFFFFF",
                        border_radius=ft.BorderRadius.all(12),
                        border=ft.Border.all(1, "#E2E8F0"),
                        clip_behavior=ft.ClipBehavior.HARD_EDGE,
                        content=ft.Column(
                            spacing=0,
                            controls=[
                                ft.Container(
                                    padding=ft.Padding.symmetric(horizontal=18, vertical=14),
                                    border=ft.Border(bottom=ft.BorderSide(1, "#E2E8F0")),
                                    content=ft.Row(
                                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                        controls=[
                                            ft.Row(
                                                spacing=8,
                                                controls=[
                                                    ft.Icon(ft.Icons.TIMELINE, size=20, color="#0F172A"),
                                                    ft.Text(
                                                        "Historial y estado por cuenta",
                                                        size=15,
                                                        weight=ft.FontWeight.W_700,
                                                        color="#0F172A",
                                                    ),
                                                ],
                                            ),
                                            ft.Row(
                                                spacing=14,
                                                controls=[
                                                    ft.Row(
                                                        spacing=10,
                                                        controls=[
                                                            ft.Row(
                                                                spacing=4,
                                                                controls=[
                                                                    ft.Icon(ft.Icons.CHECK_CIRCLE, size=15, color="#15803D"),
                                                                    ft.Text("Pagado", size=12, weight=ft.FontWeight.W_600, color="#64748B"),
                                                                ],
                                                            ),
                                                            ft.Row(
                                                                spacing=4,
                                                                controls=[
                                                                    ft.Icon(ft.Icons.ERROR, size=15, color="#B91C1C"),
                                                                    ft.Text("Debe", size=12, weight=ft.FontWeight.W_600, color="#64748B"),
                                                                ],
                                                            ),
                                                        ],
                                                    ),
                                                    ft.Row(
                                                        spacing=4,
                                                        controls=[
                                                            ft.Container(
                                                                padding=ft.Padding.symmetric(horizontal=10, vertical=5),
                                                                border_radius=ft.BorderRadius.all(7),
                                                                bgcolor="#0F172A" if not only_debt else "#F8FAFC",
                                                                border=ft.Border.all(1, "#0F172A" if not only_debt else "#E2E8F0"),
                                                                on_click=lambda e: set_only_debt(False),
                                                                content=ft.Text(
                                                                    "Todos",
                                                                    size=12,
                                                                    weight=ft.FontWeight.W_600,
                                                                    color="#FFFFFF" if not only_debt else "#475569",
                                                                ),
                                                            ),
                                                            ft.Container(
                                                                padding=ft.Padding.symmetric(horizontal=10, vertical=5),
                                                                border_radius=ft.BorderRadius.all(7),
                                                                bgcolor="#0F172A" if only_debt else "#F8FAFC",
                                                                border=ft.Border.all(1, "#0F172A" if only_debt else "#E2E8F0"),
                                                                on_click=lambda e: set_only_debt(True),
                                                                content=ft.Text(
                                                                    "Solo deudas",
                                                                    size=12,
                                                                    weight=ft.FontWeight.W_600,
                                                                    color="#FFFFFF" if only_debt else "#475569",
                                                                ),
                                                            ),
                                                        ],
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                ),
                                ft.Row(
                                    spacing=0,
                                    vertical_alignment=ft.CrossAxisAlignment.START,
                                    controls=[
                                        ft.Container(
                                            width=142,
                                            border=ft.Border(right=ft.BorderSide(1, "#F1F5F9")),
                                            content=ft.Column(spacing=0, controls=left_account_cells),
                                        ),
                                        ft.Container(
                                            width=grouped_col_width,
                                            opacity=1.0,
                                            clip_behavior=ft.ClipBehavior.HARD_EDGE,
                                            animate=anim_cfg,
                                            animate_opacity=anim_cfg,
                                            bgcolor="#FAFBFD",
                                            border=ft.Border(
                                                right=ft.BorderSide(1 if grouped_col_width else 0, "#CBD5E1")
                                            ),
                                            content=ft.Column(spacing=0, controls=grouped_prev_cells),
                                        ),
                                        ft.Container(
                                            expand=True,
                                            height=total_table_height,
                                            clip_behavior=ft.ClipBehavior.HARD_EDGE,
                                            content=ft.GestureDetector(
                                                drag_interval=16,
                                                on_horizontal_drag_start=on_drag_start,
                                                on_horizontal_drag_update=on_drag_update,
                                                on_horizontal_drag_end=on_drag_end,
                                                on_horizontal_drag_cancel=on_drag_cancel,
                                                content=ft.Stack(
                                                    controls=[
                                                        ft.Container(
                                                            left=clamped_translate,
                                                            top=0,
                                                            width=months_len * slot_width,
                                                            height=total_table_height,
                                                            animate_position=None
                                                            if is_dragging
                                                            else ft.Animation(220, ft.AnimationCurve.EASE_OUT),
                                                            content=ft.Row(
                                                                spacing=0,
                                                                vertical_alignment=ft.CrossAxisAlignment.START,
                                                                controls=month_columns_controls,
                                                            ),
                                                        )
                                                    ]
                                                ),
                                            ),
                                        ),
                                        ft.Container(
                                            width=146,
                                            bgcolor="#FFFFFF",
                                            border=ft.Border(left=ft.BorderSide(1, "#E2E8F0")),
                                            shadow=ft.BoxShadow(
                                                spread_radius=0,
                                                blur_radius=10,
                                                color="#080F172A",
                                                offset=ft.Offset(-4, 0),
                                            ),
                                            content=ft.Column(spacing=0, controls=balance_cells),
                                        ),
                                    ],
                                ),
                                ft.Container(
                                    padding=ft.Padding.symmetric(horizontal=18, vertical=10),
                                    bgcolor="#F8FAFC",
                                    border=ft.Border(top=ft.BorderSide(1, "#E2E8F0")),
                                    content=ft.Row(
                                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                        controls=[
                                            ft.Row(
                                                spacing=6,
                                                controls=[
                                                    ft.Icon(ft.Icons.SWIPE, size=16, color="#64748B"),
                                                    ft.Text(
                                                        "Desliza los meses hacia la derecha para retroceder en el historial",
                                                        size=11,
                                                        color="#64748B",
                                                    ),
                                                ],
                                            ),
                                            ft.Row(
                                                spacing=4,
                                                controls=[
                                                    ft.IconButton(
                                                        icon=ft.Icons.CHEVRON_LEFT,
                                                        icon_size=17,
                                                        disabled=live_end <= min_end_idx,
                                                        on_click=lambda e: set_end_idx(
                                                            lambda v: max(min_end_idx, v - 1)
                                                        ),
                                                    ),
                                                    ft.IconButton(
                                                        icon=ft.Icons.CHEVRON_RIGHT,
                                                        icon_size=17,
                                                        disabled=live_end >= max_end_idx,
                                                        on_click=lambda e: set_end_idx(
                                                            lambda v: min(max_end_idx, v + 1)
                                                        ),
                                                    ),
                                                ],
                                            ),
                                        ],
                                    ),
                                ),
                            ],
                        ),
                    ),
                ],
            ),
        ),
    )

    drop_zone_overlay = ft.Container(
        visible=drop_overlay_open,
        expand=True,
        bgcolor="#990F172A",
        alignment=ft.Alignment(0, 0),
        padding=ft.Padding.all(20),
        content=ft.Container(
            width=620,
            bgcolor="#FFFFFF",
            border_radius=ft.BorderRadius.all(18),
            border=ft.Border.all(1, "#E2E8F0"),
            padding=ft.Padding.all(24),
            shadow=ft.BoxShadow(blur_radius=24, color="#330F172A", offset=ft.Offset(0, 10)),
            content=ft.Column(
                tight=True,
                spacing=18,
                controls=[
                    build_modal_heading(
                        "Importar movimientos",
                        "Carga consumos PRIMAX, pagos o depósitos desde una hoja de cálculo",
                        ft.Icons.UPLOAD_FILE,
                        lambda e: set_drop_overlay_open(False),
                    ),
                    ft.Container(
                        padding=ft.Padding.all(22),
                        bgcolor="#F8FAFC",
                        border=ft.Border.all(1, "#CBD5E1"),
                        border_radius=ft.BorderRadius.all(14),
                        content=ft.Column(
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                            spacing=8,
                            controls=[
                                icon_box(
                                    ft.Icons.DRIVE_FOLDER_UPLOAD,
                                    "#E0F2FE",
                                    "#0369A1",
                                    size=54,
                                    icon_size=28,
                                ),
                                ft.Text(
                                    "Seleccionar archivo Excel o CSV",
                                    size=15,
                                    weight=ft.FontWeight.W_700,
                                    color="#0F172A",
                                ),
                                ft.Text(
                                    "Formatos compatibles: .xlsx, .xlsm y .csv",
                                    size=11,
                                    color="#64748B",
                                ),
                                ft.Button(
                                    "Buscar en el equipo",
                                    icon=ft.Icons.FOLDER_OPEN,
                                    on_click=handle_pick_excel,
                                    style=ft.ButtonStyle(
                                        bgcolor="#0F172A",
                                        color="#FFFFFF",
                                        shape=ft.RoundedRectangleBorder(radius=9),
                                    ),
                                ),
                            ],
                        ),
                    ),
                    ft.Text(
                        "El arrastre de archivos desde el escritorio no está disponible en esta versión de Flet.",
                        size=11,
                        color="#64748B",
                    ),
                    ft.Row(
                        spacing=8,
                        controls=[
                            build_text_field(
                                value=drop_path_input,
                                on_change=lambda e: set_drop_path_input(e.control.value),
                                on_submit=lambda e: procesar_ruta_excel(e.control.value),
                                hint_text="O pega la ruta del archivo...",
                                expand=True,
                            ),
                            ft.Button(
                                "Cargar",
                                disabled=not bool(drop_path_input.strip()),
                                on_click=lambda e: procesar_ruta_excel(drop_path_input),
                                style=ft.ButtonStyle(
                                    bgcolor="#E2E8F0",
                                    color="#0F172A",
                                    shape=ft.RoundedRectangleBorder(radius=9),
                                ),
                            ),
                        ],
                    ),
                ],
            ),
        ),
    )

    cloud_path_modal = build_modal_surface(
        visible=cloud_path_modal_open,
        width=500,
        content=ft.Column(
            tight=True,
            spacing=18,
            controls=[
                build_modal_heading(
                    "Carpeta de respaldo",
                    "Pega la ruta de la carpeta que deseas sincronizar",
                    ft.Icons.FOLDER_OPEN,
                    lambda e: set_cloud_path_modal_open(False),
                ),
                ft.Container(
                    visible=cloud_picker_error is not None,
                    padding=ft.Padding.all(12),
                    bgcolor="#FFFBEB",
                    border=ft.Border.all(1, "#FDE68A"),
                    border_radius=ft.BorderRadius.all(10),
                    content=ft.Text(
                        cloud_picker_error or "",
                        size=11,
                        color="#92400E",
                    ),
                ),
                build_text_field(
                    hint_text="Ej.: /home/usuario/Documentos/Respaldo",
                    value=cloud_path_input,
                    on_change=lambda e: set_cloud_path_input(e.control.value),
                ),
                ft.Row(
                    alignment=ft.MainAxisAlignment.END,
                    spacing=8,
                    controls=[
                        ft.TextButton(
                            "Cancelar",
                            on_click=lambda e: set_cloud_path_modal_open(False),
                        ),
                        ft.Button(
                            "Guardar carpeta",
                            icon=ft.Icons.CHECK,
                            on_click=guardar_ruta_carpeta_nube,
                            style=ft.ButtonStyle(
                                bgcolor="#0F172A",
                                color="#FFFFFF",
                                shape=ft.RoundedRectangleBorder(radius=9),
                            ),
                        ),
                    ],
                ),
            ],
        ),
    )

    selected_photo_path = Path(dep_photo_src) if dep_photo_src else None
    deposit_photo_preview = (
        ft.Image(
            src=selected_photo_path.read_bytes(),
            width=400,
            height=150,
            fit=ft.BoxFit.CONTAIN,
            border_radius=ft.BorderRadius.all(8),
        )
        if selected_photo_path is not None and selected_photo_path.is_file()
        else None
    )
    deposit_modal = build_modal_surface(
        visible=deposit_modal_open,
        width=470,
        content=ft.Column(
            tight=True,
            spacing=18,
            controls=[
                build_modal_heading(
                    "Registrar depósito",
                    "Añade el monto y guarda el comprobante en tu respaldo",
                    ft.Icons.ADD_CARD,
                    lambda e: set_deposit_modal_open(False),
                    icon_bg="#ECFDF5",
                    icon_color="#15803D",
                ),
                ft.Container(
                    padding=ft.Padding.all(14),
                    bgcolor="#F8FAFC",
                    border=ft.Border.all(1, "#E2E8F0"),
                    border_radius=ft.BorderRadius.all(12),
                    content=ft.Column(
                        spacing=10,
                        controls=[
                            ft.Text("DETALLES DEL DEPÓSITO", size=10, weight=ft.FontWeight.W_700, color="#64748B"),
                            build_text_field(
                                label="Fecha",
                                hint_text="AAAA-MM-DD",
                                value=dep_date_val,
                                on_change=lambda e: set_dep_date_val(e.control.value),
                            ),
                            build_text_field(
                                label="Monto depositado ($)",
                                value=dep_amount_val,
                                on_change=lambda e: set_dep_amount_val(e.control.value),
                                hint_text="150,57",
                            ),
                            build_text_field(
                                label="Nota (opcional)",
                                value=dep_note_val,
                                on_change=lambda e: set_dep_note_val(e.control.value),
                            ),
                            ft.OutlinedButton(
                                (
                                    f"Cambiar comprobante · {selected_photo_path.name}"
                                    if selected_photo_path
                                    else "Adjuntar foto del comprobante"
                                ),
                                icon=ft.Icons.ADD_A_PHOTO,
                                on_click=handle_pick_receipt_photo,
                                style=ft.ButtonStyle(
                                    color="#15803D" if dep_photo_src else "#334155",
                                    side=ft.BorderSide(1, "#15803D" if dep_photo_src else "#CBD5E1"),
                                    shape=ft.RoundedRectangleBorder(radius=9),
                                ),
                            ),
                            deposit_photo_preview
                            if deposit_photo_preview
                            else ft.Text(
                                "Puedes adjuntar una imagen JPG, PNG o WebP.",
                                size=11,
                                color="#64748B",
                            ),
                        ],
                    ),
                ),
                ft.Row(
                    alignment=ft.MainAxisAlignment.END,
                    spacing=8,
                    controls=[
                        ft.TextButton("Cancelar", on_click=lambda e: set_deposit_modal_open(False)),
                        ft.Button(
                            "Guardar depósito",
                            icon=ft.Icons.CHECK,
                            on_click=handle_save_deposit,
                            style=ft.ButtonStyle(
                                bgcolor="#0F172A",
                                color="#FFFFFF",
                                shape=ft.RoundedRectangleBorder(radius=9),
                            ),
                        ),
                    ],
                ),
            ],
        ),
    )

    edit_account_modal = build_modal_surface(
        visible=edit_plate is not None,
        width=440,
        content=ft.Column(
            tight=True,
            spacing=18,
            controls=[
                build_modal_heading(
                    f"Editar cuenta · {edit_plate or ''}",
                    "Personaliza el nombre, cupo y rol de esta placa",
                    ft.Icons.DIRECTIONS_CAR,
                    lambda e: set_edit_plate(None),
                ),
                ft.Container(
                    padding=ft.Padding.all(14),
                    bgcolor="#F8FAFC",
                    border=ft.Border.all(1, "#E2E8F0"),
                    border_radius=ft.BorderRadius.all(12),
                    content=ft.Column(
                        spacing=10,
                        controls=[
                            build_text_field(
                                label="Nombre o alias",
                                hint_text="Si queda vacío, se muestra la placa",
                                value=edit_alias_val,
                                on_change=lambda e: set_edit_alias_val(e.control.value),
                            ),
                            build_text_field(
                                label="Cupo mensual ($)",
                                value=edit_quota_val,
                                on_change=lambda e: set_edit_quota_val(e.control.value),
                                hint_text="0,00",
                            ),
                            ft.Container(
                                padding=ft.Padding.symmetric(horizontal=12, vertical=8),
                                bgcolor="#FFFFFF",
                                border=ft.Border.all(1, "#E2E8F0"),
                                border_radius=ft.BorderRadius.all(9),
                                content=ft.Row(
                                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                    controls=[
                                        ft.Column(
                                            spacing=2,
                                            controls=[
                                                ft.Text("Cuenta principal", size=12, weight=ft.FontWeight.W_700, color="#334155"),
                                                ft.Text("No se cobra como cuenta de terceros", size=10, color="#64748B"),
                                            ],
                                        ),
                                        ft.Switch(
                                            value=edit_owner_val,
                                            on_change=lambda e: set_edit_owner_val(e.control.value),
                                        ),
                                    ],
                                ),
                            ),
                        ],
                    ),
                ),
                ft.Row(
                    alignment=ft.MainAxisAlignment.END,
                    spacing=8,
                    controls=[
                        ft.TextButton("Cancelar", on_click=lambda e: set_edit_plate(None)),
                        ft.Button(
                            "Guardar cambios",
                            icon=ft.Icons.CHECK,
                            on_click=guardar_editor_cuenta,
                            style=ft.ButtonStyle(
                                bgcolor="#0F172A",
                                color="#FFFFFF",
                                shape=ft.RoundedRectangleBorder(radius=9),
                            ),
                        ),
                    ],
                ),
            ],
        ),
    )

    preview_controls = []
    if preview_month_data is not None:
        for dep in preview_month_data["deposits_list"]:
            img_path = cloud_dir / dep.receipt_rel_path if dep.receipt_rel_path else None
            has_img = img_path is not None and img_path.is_file()
            preview_controls.append(
                ft.Container(
                    bgcolor="#F8FAFC",
                    border=ft.Border.all(1, "#E2E8F0"),
                    border_radius=ft.BorderRadius.all(10),
                    padding=ft.Padding.all(12),
                    content=ft.Column(
                        spacing=8,
                        controls=[
                            ft.Row(
                                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                                controls=[
                                    ft.Text(dep.date_str, size=12, weight=ft.FontWeight.W_600, color="#475569"),
                                    ft.Text(
                                        formatear_moneda(dep.amount),
                                        size=15,
                                        weight=ft.FontWeight.W_800,
                                        color="#15803D",
                                    ),
                                ],
                            ),
                            ft.Text(dep.note, size=12, color="#64748B", visible=bool(dep.note)),
                            ft.Image(
                                src=img_path.read_bytes(),
                                width=340,
                                height=220,
                                fit=ft.BoxFit.CONTAIN,
                                border_radius=ft.BorderRadius.all(8),
                            )
                            if has_img
                            else ft.Container(
                                height=72,
                                bgcolor="#FFFFFF",
                                border_radius=ft.BorderRadius.all(8),
                                border=ft.Border.all(1, "#E2E8F0"),
                                alignment=ft.Alignment(0, 0),
                                content=ft.Text("Sin foto adjunta para este depósito", size=12, color="#94A3B8"),
                            ),
                        ],
                    ),
                )
            )

    preview_modal = build_modal_surface(
        visible=preview_month_data is not None,
        width=470,
        content=ft.Column(
            tight=True,
            spacing=16,
            controls=[
                build_modal_heading(
                    f"Depósitos · {preview_month_data['full'] if preview_month_data else ''}",
                    "Toca el monto en el historial para ver sus comprobantes",
                    ft.Icons.RECEIPT_LONG,
                    lambda e: set_preview_month_data(None),
                    icon_bg="#ECFDF5",
                    icon_color="#15803D",
                ),
                ft.Column(
                    scroll=ft.ScrollMode.HIDDEN,
                    spacing=10,
                    controls=preview_controls,
                ),
            ],
        ),
    )

    error_modal = ft.Container(
        visible=error_message is not None,
        expand=True,
        bgcolor="#730F172A",
        alignment=ft.Alignment(0, 0),
        content=ft.Container(
            width=390,
            bgcolor="#FFFFFF",
            border_radius=ft.BorderRadius.all(14),
            border=ft.Border.all(1, "#FECACA"),
            padding=ft.Padding.all(20),
            content=ft.Column(
                tight=True,
                spacing=12,
                controls=[
                    ft.Row(
                        spacing=10,
                        controls=[
                            icon_box(ft.Icons.ERROR, "#FEF2F2", "#B91C1C", size=38, icon_size=20),
                            ft.Text(
                                "No se pudo completar la operación",
                                size=15,
                                weight=ft.FontWeight.W_700,
                                color="#7F1D1D",
                            ),
                        ],
                    ),
                    ft.Text(error_message or "", size=13, color="#334155"),
                    ft.Row(
                        alignment=ft.MainAxisAlignment.END,
                        controls=[
                            ft.Button(
                                "Cerrar",
                                on_click=lambda e: set_error_message(None),
                                style=ft.ButtonStyle(
                                    bgcolor="#B91C1C",
                                    color="#FFFFFF",
                                    shape=ft.RoundedRectangleBorder(radius=8),
                                ),
                            )
                        ],
                    ),
                ],
            ),
        ),
    )

    zoom_controls = ft.Container(
        right=18,
        bottom=18,
        bgcolor="#FFFFFF",
        border=ft.Border.all(1, "#E2E8F0"),
        border_radius=ft.BorderRadius.all(12),
        padding=ft.Padding.symmetric(horizontal=4, vertical=3),
        shadow=ft.BoxShadow(
            spread_radius=0,
            blur_radius=12,
            color="#1A0F172A",
            offset=ft.Offset(0, 3),
        ),
        content=ft.Row(
            tight=True,
            spacing=1,
            controls=[
                ft.IconButton(
                    icon=ft.Icons.REMOVE,
                    icon_size=17,
                    tooltip="Alejar",
                    on_click=zoom_dashboard_out,
                ),
                ft.TextButton(
                    f"{zoom_percent}%",
                    tooltip="Restablecer zoom",
                    on_click=reset_dashboard_zoom,
                ),
                ft.IconButton(
                    icon=ft.Icons.ADD,
                    icon_size=17,
                    tooltip="Acercar",
                    on_click=zoom_dashboard_in,
                ),
            ],
        ),
    )

    return ft.Stack(
        expand=True,
        controls=[
            main_dashboard,
            zoom_controls,
            drop_zone_overlay,
            cloud_path_modal,
            deposit_modal,
            edit_account_modal,
            preview_modal,
            error_modal,
        ],
    )


def main(page: ft.Page):
    page.title = "PRIMAX · Control de Flota"
    page.bgcolor = "#F4F6F8"
    page.padding = 0
    page.window.width = 1040
    page.window.height = 840
    page.window.min_width = 760
    page.window.min_height = 640
    page.theme_mode = ft.ThemeMode.LIGHT
    page.theme = ft.Theme(
        font_family="Plus Jakarta Sans",
        color_scheme_seed="#0F172A",
    )
    page.render(App)


if __name__ == "__main__":
    #Ejecutar en escritori no en web
    ft.run(main)