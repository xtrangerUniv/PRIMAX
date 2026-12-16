import asyncio
import sys
from datetime import datetime
from pathlib import Path
from uuid import uuid4
import flet as ft
from config import (
    DEFAULT_CLOUD_DIR,
    REAL_FLUJO_XLSX,
)
from engine import (
    calcular_corte_historial,
    construir_modelo_vista,
    formatear_moneda,
)
from excel_io import importar_archivo_excel
from models import AccountConfig, CardDeposit, ConsumptionTx, FlotaState
from storage import cargar_estado, comprimir_comprobante_jpg, guardar_estado_atomico
from ui_components import (
    amount_pill,
    build_kpi_card,
    build_modal_heading,
    build_modal_surface,
    build_primax_card,
    HistoryMonthTrack,
    build_text_field,
    build_vehicle_quota_card,
    icon_box,
)


def parsear_fecha_formulario(value: str) -> datetime:
    raw = value.strip()
    for date_format in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(raw, date_format)
        except ValueError:
            continue
    raise ValueError("Ingresa la fecha como DD/MM/AA o DD/MM/AAAA.")


def leer_valor_campo(ref: ft.Ref[ft.TextField]) -> str:
    if ref.current is None:
        raise RuntimeError("El campo de entrada todavía no está disponible.")
    return ref.current.value or ""


def eliminar_comprobante(cloud_dir: Path, receipt_rel_path: str) -> None:
    receipt = (cloud_dir / receipt_rel_path).resolve()
    receipt_root = (cloud_dir / "comprobantes").resolve()
    try:
        receipt.relative_to(receipt_root)
        if receipt.is_file():
            receipt.unlink()
    except ValueError:
        return


def inicializar_datos_aplicacion(cloud_dir: Path) -> tuple[FlotaState, str | None]:
    cloud_dir.mkdir(parents=True, exist_ok=True)
    estado = cargar_estado(cloud_dir)
    state_was_missing = estado is None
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

    error_inicio = None
    try:
        source_stat = REAL_FLUJO_XLSX.stat()
        source_signature = f"{source_stat.st_size}:{source_stat.st_mtime_ns}"
        signature_path = cloud_dir / ".flujo_fm_2026.signature"
        cached_signature = (
            signature_path.read_text(encoding="utf-8").strip()
            if signature_path.is_file()
            else ""
        )
        if state_was_missing or cached_signature != source_signature:
            estado, _ = importar_archivo_excel(
                REAL_FLUJO_XLSX,
                estado,
                only_sheet="FLUJO PROYECTO",
            )
            guardar_estado_atomico(cloud_dir, estado)
            signature_path.write_text(source_signature, encoding="utf-8")
    except Exception as exc:
        error_inicio = str(exc)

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

    cloud_dir = ft.use_memo(lambda: DEFAULT_CLOUD_DIR, dependencies=[])
    flota_state, set_flota_state = ft.use_state(FlotaState())
    state_store = ft.use_memo(lambda: {"value": flota_state}, dependencies=[])
    state_update_lock = ft.use_memo(lambda: asyncio.Lock(), dependencies=[])
    is_initializing, set_is_initializing = ft.use_state(True)
    error_message, set_error_message = ft.use_state(None)
    status_banner, set_status_banner = ft.use_state(None)
    status_generation = ft.use_memo(lambda: {"value": 0}, dependencies=[])
    error_generation = ft.use_memo(lambda: {"value": 0}, dependencies=[])

    def serialize_state_update(handler):
        async def serialized_handler(*args, **kwargs):
            async with state_update_lock:
                return await handler(*args, **kwargs)

        return serialized_handler

    async def clear_status_after_delay(generation: int):
        await asyncio.sleep(4)
        if status_generation["value"] == generation:
            set_status_banner(None)

    async def clear_error_after_delay(generation: int):
        await asyncio.sleep(7)
        if error_generation["value"] == generation:
            set_error_message(None)

    def show_status(message: str):
        status_generation["value"] += 1
        generation = status_generation["value"]
        set_status_banner(message)
        page.run_task(clear_status_after_delay, generation)

    def show_error(message: str):
        preservar_campos_formulario()
        error_generation["value"] += 1
        generation = error_generation["value"]
        set_error_message(message)
        page.run_task(clear_error_after_delay, generation)

    def dismiss_status(_e):
        status_generation["value"] += 1
        set_status_banner(None)

    def dismiss_error(_e):
        error_generation["value"] += 1
        set_error_message(None)

    async def initialize_application():
        try:
            async with state_update_lock:
                initial_state, initial_error = await asyncio.to_thread(
                    inicializar_datos_aplicacion,
                    cloud_dir,
                )
                state_store["value"] = initial_state
                set_flota_state(initial_state)
            if initial_error is not None:
                show_error(initial_error)
        except Exception as exc:
            show_error(str(exc))
        finally:
            set_is_initializing(False)

    ft.use_effect(initialize_application, dependencies=[])

    only_debt, set_only_debt = ft.use_state(False)
    drop_overlay_open, set_drop_overlay_open = ft.use_state(False)
    drop_path_ref = ft.Ref[ft.TextField]()

    deposit_modal_open, set_deposit_modal_open = ft.use_state(False)
    dep_date_val, set_dep_date_val = ft.use_state(datetime.now().strftime("%d/%m/%Y"))
    dep_amount_val, set_dep_amount_val = ft.use_state("")
    dep_note_val, set_dep_note_val = ft.use_state("")
    dep_date_ref = ft.Ref[ft.TextField]()
    dep_amount_ref = ft.Ref[ft.TextField]()
    dep_note_ref = ft.Ref[ft.TextField]()
    dep_photo_src, set_dep_photo_src = ft.use_state("")
    edit_deposit_id, set_edit_deposit_id = ft.use_state(None)
    pending_delete_deposit, set_pending_delete_deposit = ft.use_state(None)
    entry_tab, set_entry_tab = ft.use_state(0)
    consumption_plate_val, set_consumption_plate_val = ft.use_state("")
    consumption_date_val, set_consumption_date_val = ft.use_state(
        datetime.now().strftime("%d/%m/%Y")
    )
    consumption_amount_val, set_consumption_amount_val = ft.use_state("")
    consumption_plate_ref = ft.Ref[ft.TextField]()
    consumption_date_ref = ft.Ref[ft.TextField]()
    consumption_amount_ref = ft.Ref[ft.TextField]()
    account_plate_val, set_account_plate_val = ft.use_state("")
    account_quota_val, set_account_quota_val = ft.use_state("")
    account_plate_ref = ft.Ref[ft.TextField]()
    account_quota_ref = ft.Ref[ft.TextField]()

    edit_plate, set_edit_plate = ft.use_state(None)
    edit_alias_val, set_edit_alias_val = ft.use_state("")
    edit_quota_val, set_edit_quota_val = ft.use_state("")
    edit_owner_val, set_edit_owner_val = ft.use_state(False)
    edit_alias_ref = ft.Ref[ft.TextField]()
    edit_quota_ref = ft.Ref[ft.TextField]()
    edit_owner_ref = ft.Ref[ft.Switch]()

    def preservar_campos_formulario():
        field_values = (
            (dep_date_ref, set_dep_date_val),
            (dep_amount_ref, set_dep_amount_val),
            (dep_note_ref, set_dep_note_val),
            (consumption_plate_ref, set_consumption_plate_val),
            (consumption_date_ref, set_consumption_date_val),
            (consumption_amount_ref, set_consumption_amount_val),
            (account_plate_ref, set_account_plate_val),
            (account_quota_ref, set_account_quota_val),
            (edit_alias_ref, set_edit_alias_val),
            (edit_quota_ref, set_edit_quota_val),
        )
        for field_ref, set_value in field_values:
            if field_ref.current is not None:
                set_value(field_ref.current.value or "")
        if edit_owner_ref.current is not None:
            set_edit_owner_val(bool(edit_owner_ref.current.value))

    preview_month_data, set_preview_month_data = ft.use_state(None)
    viewer_ref = ft.Ref[ft.InteractiveViewer]()
    zoom_percent, set_zoom_percent = ft.use_state(100)

    def handle_deposit_date_change(e):
        if e.control.value:
            preservar_campos_formulario()
            set_dep_date_val(e.control.value.strftime("%d/%m/%Y"))

    def handle_consumption_date_change(e):
        if e.control.value:
            preservar_campos_formulario()
            set_consumption_date_val(e.control.value.strftime("%d/%m/%Y"))

    deposit_date_picker = ft.use_memo(
        lambda: ft.DatePicker(
            value=datetime.now(),
            current_date=datetime.now(),
            first_date=datetime(1900, 1, 1),
            last_date=datetime(2100, 12, 31),
            locale=ft.Locale("es", "EC"),
            entry_mode=ft.DatePickerEntryMode.CALENDAR,
            help_text="Selecciona la fecha del depósito",
            cancel_text="Cancelar",
            confirm_text="Aceptar",
            on_change=handle_deposit_date_change,
        ),
        dependencies=[],
    )
    consumption_date_picker = ft.use_memo(
        lambda: ft.DatePicker(
            value=datetime.now(),
            current_date=datetime.now(),
            first_date=datetime(1900, 1, 1),
            last_date=datetime(2100, 12, 31),
            locale=ft.Locale("es", "EC"),
            entry_mode=ft.DatePickerEntryMode.CALENDAR,
            help_text="Selecciona la fecha del consumo",
            cancel_text="Cancelar",
            confirm_text="Aceptar",
            on_change=handle_consumption_date_change,
        ),
        dependencies=[],
    )

    model = ft.use_memo(lambda: construir_modelo_vista(flota_state), dependencies=[flota_state])
    months_len = len(model["months"])
    window_size = max(1, model["window_size"])
    min_end_idx = window_size - 1
    max_end_idx = max(0, months_len - 1)
    current_end_idx = next(
        index for index, month in enumerate(model["months"])
        if month["id"] == model["current_ym"]
    )
    container_max_width = 1180 if window_size > 3 else 880
    zoom_factor = zoom_percent / 100
    viewport_page_width, viewport_page_height = viewport_size
    dashboard_width = min(container_max_width, viewport_page_width or container_max_width)
    dashboard_height = (viewport_page_height or 840) / zoom_factor

    history_month_offset, set_history_month_offset = ft.use_state(0)
    clamped_end = max(
        min_end_idx,
        min(max_end_idx, current_end_idx - history_month_offset),
    )
    base_start = max(0, clamped_end - window_size + 1)
    grouped_col_width = 122 if months_len > window_size else 0
    has_grouped_history = base_start > 0

    history_width = max(
        float(window_size),
        dashboard_width
        - 48
        - 142
        - grouped_col_width
        - 146,
    )
    slot_width = history_width / window_size
    corte = ft.use_memo(
        lambda: calcular_corte_historial(model, base_start, clamped_end, only_debt),
        dependencies=[model, base_start, clamped_end, only_debt],
    )

    async def persistir_estado(nuevo_estado: FlotaState):
        await asyncio.to_thread(guardar_estado_atomico, cloud_dir, nuevo_estado)
        state_store["value"] = nuevo_estado
        set_flota_state(nuevo_estado)

    @serialize_state_update
    async def procesar_ruta_excel(ruta_str: str):
        limpia = ruta_str.strip().strip('"').strip("'")
        if not limpia:
            return
        try:
            estado_actual = state_store["value"]
            nuevo_estado, conteo = await asyncio.to_thread(
                importar_archivo_excel,
                Path(limpia),
                estado_actual,
            )
            await persistir_estado(nuevo_estado)
            set_drop_overlay_open(False)
            if drop_path_ref.current is not None:
                drop_path_ref.current.value = ""
            show_status(
                f"Actualizado: +{conteo['consumos']} consumos, +{conteo['pagos']} pagos, +{conteo['depositos']} depósitos"
            )
        except Exception as exc:
            set_drop_overlay_open(False)
            show_error(str(exc))

    async def handle_pick_excel(e):
        try:
            files = await file_picker.pick_files(
                allow_multiple=False,
                allowed_extensions=["xlsx", "xlsm", "csv"],
            )
        except Exception as exc:
            show_error(f"No se pudo abrir el selector de archivos: {exc}")
            return
        if files and files[0].path:
            await procesar_ruta_excel(files[0].path)

    async def handle_pick_receipt_photo(e):
        try:
            files = await file_picker.pick_files(
                allow_multiple=False,
                allowed_extensions=["jpg", "jpeg", "png", "webp"],
            )
        except Exception as exc:
            show_error(f"No se pudo abrir el selector de imágenes: {exc}")
            return
        if files and files[0].path:
            preservar_campos_formulario()
            set_dep_photo_src(files[0].path)

    def abrir_calendario(picker: ft.DatePicker, value: str):
        try:
            picker.value = parsear_fecha_formulario(value)
        except ValueError:
            picker.value = datetime.now()
        page.show_dialog(picker)

    def abrir_calendario_deposito(e):
        abrir_calendario(deposit_date_picker, leer_valor_campo(dep_date_ref))

    def abrir_calendario_consumo(e):
        abrir_calendario(consumption_date_picker, leer_valor_campo(consumption_date_ref))

    def abrir_editor_deposito(deposito: CardDeposit):
        set_edit_deposit_id(deposito.deposit_id)
        set_dep_date_val(
            datetime.strptime(deposito.date_str, "%Y-%m-%d").strftime("%d/%m/%Y")
        )
        set_dep_amount_val(str(deposito.amount))
        set_dep_note_val(deposito.note)
        set_dep_photo_src("")
        set_entry_tab(0)
        set_preview_month_data(None)
        set_deposit_modal_open(True)

    @serialize_state_update
    async def handle_save_deposit(e):
        try:
            estado_actual = state_store["value"]
            monto = float(leer_valor_campo(dep_amount_ref).replace(",", "."))
            if monto <= 0:
                raise ValueError("El monto del depósito debe ser mayor a cero.")
            dt = parsear_fecha_formulario(leer_valor_campo(dep_date_ref))
            month_key = dt.strftime("%Y-%m")
            previous = next(
                (
                    dep for dep in estado_actual.deposits
                    if dep.deposit_id == edit_deposit_id
                ),
                None,
            ) if edit_deposit_id else None
            if edit_deposit_id and previous is None:
                raise ValueError("El depósito que intentas editar ya no existe.")
            dep_id = previous.deposit_id if previous else datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            rel_photo = previous.receipt_rel_path if previous else ""
            if dep_photo_src:
                rel_photo = await asyncio.to_thread(
                    comprimir_comprobante_jpg,
                    dep_photo_src,
                    cloud_dir,
                    dep_id,
                )

            nuevo_dep = CardDeposit(
                deposit_id=dep_id,
                date_str=dt.strftime("%Y-%m-%d"),
                month_key=month_key,
                amount=round(monto, 2),
                receipt_rel_path=rel_photo,
                note=leer_valor_campo(dep_note_ref).strip(),
            )
            deposits = [
                nuevo_dep if dep.deposit_id == dep_id else dep
                for dep in estado_actual.deposits
            ] if previous else [*estado_actual.deposits, nuevo_dep]
            nuevo_estado = FlotaState(
                accounts=dict(estado_actual.accounts),
                consumptions=list(estado_actual.consumptions),
                payments=list(estado_actual.payments),
                deposits=deposits,
            )
            await persistir_estado(nuevo_estado)
            set_deposit_modal_open(False)
            set_edit_deposit_id(None)
            set_dep_amount_val("")
            set_dep_note_val("")
            set_dep_photo_src("")
            show_status(
                f"Depósito de {formatear_moneda(monto)} actualizado"
                if previous
                else f"Depósito de {formatear_moneda(monto)} guardado en nube"
            )
        except Exception as exc:
            show_error(str(exc))

    @serialize_state_update
    async def handle_save_consumption(e):
        try:
            estado_actual = state_store["value"]
            plate = "".join(
                character
                for character in leer_valor_campo(consumption_plate_ref).strip().upper()
                if character.isalnum()
            )
            if not plate:
                raise ValueError("Ingresa la placa del vehículo.")
            dt = parsear_fecha_formulario(leer_valor_campo(consumption_date_ref))
            amount = float(leer_valor_campo(consumption_amount_ref).replace(",", "."))
            if amount <= 0:
                raise ValueError("El monto del consumo debe ser mayor a cero.")

            accounts = dict(estado_actual.accounts)
            if plate not in accounts:
                accounts[plate] = AccountConfig(plate=plate)
            nuevo_estado = FlotaState(
                accounts=accounts,
                consumptions=[
                    *estado_actual.consumptions,
                    ConsumptionTx(
                        tx_id=f"manual-{uuid4().hex}",
                        plate=plate,
                        month_key=dt.strftime("%Y-%m"),
                        date_str=dt.strftime("%Y-%m-%d"),
                        amount=round(amount, 2),
                        fuel="Registro manual",
                    ),
                ],
                payments=list(estado_actual.payments),
                deposits=list(estado_actual.deposits),
            )
            await persistir_estado(nuevo_estado)
            set_consumption_amount_val("")
            set_consumption_date_val(datetime.now().strftime("%d/%m/%Y"))
            set_deposit_modal_open(False)
            show_status(
                f"Consumo de {formatear_moneda(amount)} registrado para {plate}"
            )
        except Exception as exc:
            show_error(str(exc))

    @serialize_state_update
    async def confirmar_eliminar_deposito(e):
        if pending_delete_deposit is None:
            return
        try:
            estado_actual = state_store["value"]
            deposit_id = pending_delete_deposit.deposit_id
            deposito = next(
                (dep for dep in estado_actual.deposits if dep.deposit_id == deposit_id),
                None,
            )
            if deposito is None:
                raise ValueError("El depósito que intentas eliminar ya no existe.")
            nuevo_estado = FlotaState(
                accounts=dict(estado_actual.accounts),
                consumptions=list(estado_actual.consumptions),
                payments=list(estado_actual.payments),
                deposits=[
                    dep for dep in estado_actual.deposits
                    if dep.deposit_id != deposit_id
                ],
            )
            await persistir_estado(nuevo_estado)
            set_pending_delete_deposit(None)
            set_preview_month_data(None)

            cleanup_error = None
            if deposito.receipt_rel_path:
                try:
                    await asyncio.to_thread(
                        eliminar_comprobante,
                        cloud_dir,
                        deposito.receipt_rel_path,
                    )
                except OSError as exc:
                    cleanup_error = str(exc)
            if cleanup_error:
                show_error(
                    f"El depósito se eliminó, pero no se pudo borrar su imagen: {cleanup_error}"
                )
            else:
                show_status("Depósito e imagen eliminados")
        except Exception as exc:
            show_error(str(exc))

    def abrir_nuevo_deposito(e):
        set_edit_deposit_id(None)
        set_dep_date_val(datetime.now().strftime("%d/%m/%Y"))
        set_dep_amount_val("")
        set_dep_note_val("")
        set_dep_photo_src("")
        set_entry_tab(0)
        set_deposit_modal_open(True)

    def cancelar_edicion_deposito(e):
        set_deposit_modal_open(False)
        set_edit_deposit_id(None)
        set_dep_photo_src("")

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

    @serialize_state_update
    async def guardar_editor_cuenta(e):
        if not edit_plate:
            return
        try:
            estado_actual = state_store["value"]
            alias = leer_valor_campo(edit_alias_ref).strip()
            quota_value = leer_valor_campo(edit_quota_ref).strip()
            quota_num = float(quota_value.replace(",", ".")) if quota_value else 0.0
            if quota_num < 0:
                raise ValueError("El cupo mensual no puede ser negativo.")
            nuevas_cuentas = dict(estado_actual.accounts)
            nuevas_cuentas[edit_plate] = AccountConfig(
                plate=edit_plate,
                alias=alias,
                monthly_quota=round(quota_num, 2),
                is_owner=bool(edit_owner_ref.current and edit_owner_ref.current.value),
            )
            nuevo_estado = FlotaState(
                accounts=nuevas_cuentas,
                consumptions=list(estado_actual.consumptions),
                payments=list(estado_actual.payments),
                deposits=list(estado_actual.deposits),
            )
            await persistir_estado(nuevo_estado)
            set_edit_plate(None)
            show_status(f"Cuenta {edit_plate} actualizada")
        except Exception as exc:
            show_error(str(exc))

    @serialize_state_update
    async def guardar_cuenta_con_cupo(e):
        plate = "".join(
            character
            for character in leer_valor_campo(account_plate_ref).strip().upper()
            if character.isalnum()
        )
        try:
            estado_actual = state_store["value"]
            if not plate:
                raise ValueError("Ingresa la placa de la cuenta.")
            try:
                quota = float(leer_valor_campo(account_quota_ref).replace(",", "."))
            except ValueError as exc:
                raise ValueError("Ingresa un cupo mensual válido.") from exc
            if quota <= 0:
                raise ValueError("El cupo mensual debe ser mayor a cero.")

            existing = estado_actual.accounts.get(plate)
            if existing and existing.monthly_quota > 0:
                raise ValueError(
                    f"La cuenta {plate} ya tiene cupo; edítala en la lista."
                )

            accounts = dict(estado_actual.accounts)
            accounts[plate] = AccountConfig(
                plate=plate,
                alias=existing.alias if existing else "",
                monthly_quota=round(quota, 2),
                is_owner=existing.is_owner if existing else False,
            )
            nuevo_estado = FlotaState(
                accounts=accounts,
                consumptions=list(estado_actual.consumptions),
                payments=list(estado_actual.payments),
                deposits=list(estado_actual.deposits),
            )
            await persistir_estado(nuevo_estado)
            if account_plate_ref.current is not None:
                account_plate_ref.current.value = ""
            if account_quota_ref.current is not None:
                account_quota_ref.current.value = ""
            set_account_plate_val("")
            set_account_quota_val("")
            show_status(f"Cupo mensual de {plate} guardado")
        except ValueError as exc:
            show_error(str(exc))
        except Exception as exc:
            show_error(str(exc))

    def update_history_month_offset(selected_end_idx: int):
        set_history_month_offset(current_end_idx - selected_end_idx)

    quota_rows_controls = []
    for row_items in model["quota_rows"]:
        card_controls = [
            ft.Container(
                expand=2,
                content=build_vehicle_quota_card(item, model["card_balance"]),
            )
            for item in row_items
        ]
        if len(row_items) == 1:
            row_controls = [
                ft.Container(expand=2),
                card_controls[0],
                ft.Container(expand=2),
            ]
        elif len(row_items) == 2:
            row_controls = [
                ft.Container(expand=1),
                *card_controls,
                ft.Container(expand=1),
            ]
        else:
            row_controls = card_controls
        quota_rows_controls.append(
            ft.Row(
                spacing=12,
                controls=row_controls,
            )
        )

    visible_count = sum(1 for account in corte["accounts"] if account["is_visible"])
    history_row_height = 62
    total_table_height = 54 + visible_count * history_row_height + 56

    anim_cfg = ft.use_memo(
        lambda: ft.Animation(120, ft.AnimationCurve.EASE_IN_OUT),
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

    account_visibility = tuple(
        account["is_visible"] for account in corte["accounts"]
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
                    ft.Container(
                        bgcolor="#FCE7F3" if not corte["cutoff_is_current"] else "transparent",
                        border_radius=ft.BorderRadius.all(7),
                        padding=ft.Padding.symmetric(horizontal=7, vertical=3)
                        if not corte["cutoff_is_current"]
                        else ft.Padding.all(0),
                        content=ft.Text(
                            f"Hasta {corte['cutoff_label']}",
                            size=10,
                            weight=ft.FontWeight.W_700
                            if not corte["cutoff_is_current"]
                            else ft.FontWeight.NORMAL,
                            color="#BE185D" if not corte["cutoff_is_current"] else "#64748B",
                        ),
                    ),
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
                                            animation_duration=100,
                                            color="#334155",
                                            bgcolor="#FFFFFF",
                                            side=ft.BorderSide(1, "#CBD5E1"),
                                            shape=ft.RoundedRectangleBorder(radius=9),
                                        ),
                                    ),
                                    ft.Button(
                                        "Depósito",
                                        icon=ft.Icons.ADD_CARD,
                                        on_click=abrir_nuevo_deposito,
                                        style=ft.ButtonStyle(
                                            animation_duration=100,
                                            bgcolor="#0F172A",
                                            color="#FFFFFF",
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
                                    on_click=dismiss_status,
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
                                            opacity=1.0 if grouped_col_width else 0.0,
                                            clip_behavior=ft.ClipBehavior.HARD_EDGE,
                                            animate_opacity=anim_cfg,
                                            bgcolor="#FAFBFD",
                                            border=ft.Border(
                                                right=ft.BorderSide(1 if grouped_col_width else 0, "#CBD5E1")
                                            ),
                                            shadow=ft.BoxShadow(
                                                spread_radius=0,
                                                blur_radius=8,
                                                color="#100F172A",
                                                offset=ft.Offset(4, 0),
                                            )
                                            if has_grouped_history
                                            else None,
                                            content=ft.Column(spacing=0, controls=grouped_prev_cells),
                                        ),
                                        ft.Container(
                                            expand=True,
                                            height=total_table_height,
                                            clip_behavior=ft.ClipBehavior.HARD_EDGE,
                                            content=HistoryMonthTrack(
                                                months=model["months"],
                                                accounts=corte["accounts"],
                                                account_visibility=account_visibility,
                                                only_debt=only_debt,
                                                slot_width=slot_width,
                                                history_row_height=history_row_height,
                                                table_height=total_table_height,
                                                animation=anim_cfg,
                                                start_idx=base_start,
                                                window_size=window_size,
                                                max_end_idx=max_end_idx,
                                                on_deposit_click=set_preview_month_data,
                                                on_drag_progress=update_history_month_offset,
                                                on_drag_end=update_history_month_offset,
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
                                                        disabled=clamped_end <= min_end_idx,
                                                        on_click=lambda e: set_history_month_offset(
                                                            lambda value: min(
                                                                current_end_idx - min_end_idx,
                                                                value + 1,
                                                            )
                                                        ),
                                                    ),
                                                    ft.IconButton(
                                                        icon=ft.Icons.CHEVRON_RIGHT,
                                                        icon_size=17,
                                                        disabled=clamped_end >= max_end_idx,
                                                        on_click=lambda e: set_history_month_offset(
                                                            lambda value: max(
                                                                current_end_idx - max_end_idx,
                                                                value - 1,
                                                            )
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
                                        animation_duration=100,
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
                                ref=drop_path_ref,
                                on_submit=lambda e: procesar_ruta_excel(
                                    leer_valor_campo(drop_path_ref)
                                ),
                                hint_text="O pega la ruta del archivo...",
                                expand=True,
                            ),
                            ft.Button(
                                "Cargar",
                                on_click=lambda e: procesar_ruta_excel(
                                    leer_valor_campo(drop_path_ref)
                                ),
                                style=ft.ButtonStyle(
                                    animation_duration=100,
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

    editing_deposit = next(
        (
            dep for dep in flota_state.deposits
            if dep.deposit_id == edit_deposit_id
        ),
        None,
    ) if edit_deposit_id else None
    selected_photo_path = Path(dep_photo_src) if dep_photo_src else None
    photo_preview_path = selected_photo_path
    if photo_preview_path is None and editing_deposit and editing_deposit.receipt_rel_path:
        photo_preview_path = cloud_dir / editing_deposit.receipt_rel_path
    deposit_photo_preview = (
        ft.Image(
            src=str(photo_preview_path),
            width=400,
            height=150,
            fit=ft.BoxFit.CONTAIN,
            border_radius=ft.BorderRadius.all(8),
            error_content=ft.Text("No se pudo cargar la imagen.", size=11, color="#64748B"),
        )
        if photo_preview_path is not None
        else None
    )
    deposit_form = ft.Column(
        scroll=ft.ScrollMode.AUTO,
        spacing=10,
        controls=[
            ft.Text(
                "DETALLES DEL DEPÓSITO",
                size=10,
                weight=ft.FontWeight.W_700,
                color="#64748B",
            ),
            ft.Row(
                spacing=8,
                controls=[
                    build_text_field(
                        label="Fecha",
                        hint_text="DD/MM/AA o DD/MM/AAAA",
                        value=dep_date_val,
                        ref=dep_date_ref,
                        expand=True,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.CALENDAR_MONTH,
                        icon_size=19,
                        tooltip="Elegir fecha",
                        on_click=abrir_calendario_deposito,
                        style=ft.ButtonStyle(
                            animation_duration=100,
                            bgcolor="#FFFFFF",
                            side=ft.BorderSide(1, "#CBD5E1"),
                            shape=ft.RoundedRectangleBorder(radius=9),
                        ),
                    ),
                ],
            ),
            build_text_field(
                label="Monto depositado ($)",
                value=dep_amount_val,
                ref=dep_amount_ref,
                hint_text="150,57",
                width=378,
            ),
            build_text_field(
                label="Nota (opcional)",
                value=dep_note_val,
                ref=dep_note_ref,
                width=378,
            ),
            ft.OutlinedButton(
                (
                    f"Cambiar comprobante · {selected_photo_path.name}"
                    if selected_photo_path
                    else "Cambiar comprobante adjunto"
                    if editing_deposit and editing_deposit.receipt_rel_path
                    else "Adjuntar foto del comprobante"
                ),
                icon=ft.Icons.ADD_A_PHOTO,
                on_click=handle_pick_receipt_photo,
                style=ft.ButtonStyle(
                    animation_duration=100,
                    color="#15803D"
                    if dep_photo_src or (editing_deposit and editing_deposit.receipt_rel_path)
                    else "#334155",
                    side=ft.BorderSide(
                        1,
                        "#15803D"
                        if dep_photo_src or (editing_deposit and editing_deposit.receipt_rel_path)
                        else "#CBD5E1",
                    ),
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
    )
    consumption_form = ft.Column(
        scroll=ft.ScrollMode.AUTO,
        spacing=10,
        controls=[
            ft.Text(
                "DETALLES DEL CONSUMO",
                size=10,
                weight=ft.FontWeight.W_700,
                color="#64748B",
            ),
            build_text_field(
                label="Placa",
                hint_text="Ej. MDB4477",
                value=consumption_plate_val,
                ref=consumption_plate_ref,
                width=378,
            ),
            ft.Row(
                spacing=8,
                controls=[
                    build_text_field(
                        label="Fecha",
                        hint_text="DD/MM/AA o DD/MM/AAAA",
                        value=consumption_date_val,
                        ref=consumption_date_ref,
                        expand=True,
                    ),
                    ft.IconButton(
                        icon=ft.Icons.CALENDAR_MONTH,
                        icon_size=19,
                        tooltip="Elegir fecha",
                        on_click=abrir_calendario_consumo,
                        style=ft.ButtonStyle(
                            animation_duration=100,
                            bgcolor="#FFFFFF",
                            side=ft.BorderSide(1, "#CBD5E1"),
                            shape=ft.RoundedRectangleBorder(radius=9),
                        ),
                    ),
                ],
            ),
            build_text_field(
                label="Monto del consumo ($)",
                value=consumption_amount_val,
                ref=consumption_amount_ref,
                hint_text="45,00",
                width=378,
            ),
        ],
    )
    quota_accounts = sorted(
        (
            account
            for account in flota_state.accounts.values()
            if account.monthly_quota > 0
        ),
        key=lambda account: account.plate,
    )
    quota_account_rows = [
        ft.Container(
            padding=ft.Padding.symmetric(horizontal=10, vertical=8),
            bgcolor="#FFFFFF",
            border=ft.Border.all(1, "#E2E8F0"),
            border_radius=ft.BorderRadius.all(9),
            ink=True,
            tooltip="Clic para editar esta cuenta",
            on_click=lambda e, account=account: abrir_editor_cuenta(
                {
                    "plate": account.plate,
                    "alias": account.alias,
                    "quota": account.monthly_quota,
                    "is_owner": account.is_owner,
                }
            ),
            content=ft.Row(
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                controls=[
                    ft.Column(
                        spacing=1,
                        controls=[
                            ft.Text(
                                account.display_name,
                                size=12,
                                weight=ft.FontWeight.W_700,
                                color="#0F172A",
                            ),
                            ft.Text(account.plate, size=10, color="#64748B"),
                        ],
                    ),
                    ft.Row(
                        spacing=8,
                        controls=[
                            ft.Text(
                                formatear_moneda(account.monthly_quota),
                                size=12,
                                weight=ft.FontWeight.W_700,
                                color="#15803D",
                            ),
                            ft.Icon(ft.Icons.EDIT, size=14, color="#64748B"),
                        ],
                    ),
                ],
            ),
        )
        for account in quota_accounts
    ]
    account_form = ft.Column(
        scroll=ft.ScrollMode.AUTO,
        spacing=10,
        controls=[
            ft.Text(
                "AGREGAR CUPO A UNA PLACA",
                size=10,
                weight=ft.FontWeight.W_700,
                color="#64748B",
            ),
            build_text_field(
                label="Placa",
                hint_text="Ej. ABC1234",
                value=account_plate_val,
                ref=account_plate_ref,
                width=378,
            ),
            build_text_field(
                label="Cupo mensual ($)",
                hint_text="0,00",
                value=account_quota_val,
                ref=account_quota_ref,
                width=378,
            ),
            ft.Button(
                "Agregar cuenta y cupo",
                icon=ft.Icons.ADD,
                on_click=guardar_cuenta_con_cupo,
                style=ft.ButtonStyle(
                    animation_duration=100,
                    bgcolor="#0F172A",
                    color="#FFFFFF",
                    shape=ft.RoundedRectangleBorder(radius=9),
                ),
            ),
            ft.Text(
                "CUENTAS CON CUPO · Toca para editar",
                size=10,
                weight=ft.FontWeight.W_700,
                color="#64748B",
            ),
            *(
                quota_account_rows
                if quota_account_rows
                else [
                    ft.Text(
                        "Aún no hay cuentas con cupo mensual.",
                        size=11,
                        color="#64748B",
                    )
                ]
            ),
        ],
    )
    entry_tabs = ft.Tabs(
        length=3,
        selected_index=entry_tab,
        on_change=lambda e: set_entry_tab(e.control.selected_index),
        content=ft.Column(
            spacing=0,
            controls=[
                ft.TabBar(
                    visible=editing_deposit is None,
                    tabs=[
                        ft.Tab(label="Depósito", icon=ft.Icons.ADD_CARD),
                        ft.Tab(label="Consumo", icon=ft.Icons.LOCAL_GAS_STATION),
                        ft.Tab(label="Cuentas", icon=ft.Icons.DIRECTIONS_CAR),
                    ],
                    indicator_color="#15803D",
                    label_color="#0F172A",
                    unselected_label_color="#64748B",
                ),
                ft.TabBarView(
                    height=310,
                    controls=[
                        ft.Container(
                            padding=ft.Padding.only(top=12),
                            content=deposit_form,
                        ),
                        ft.Container(
                            padding=ft.Padding.only(top=12),
                            content=consumption_form,
                        ),
                        ft.Container(
                            padding=ft.Padding.only(top=12),
                            content=account_form,
                        ),
                    ],
                ),
            ],
        ),
    )
    deposit_modal = build_modal_surface(
        visible=deposit_modal_open,
        width=470,
        content=ft.Column(
            tight=True,
            spacing=12,
            controls=[
                build_modal_heading(
                    (
                        "Editar depósito"
                        if editing_deposit
                        else "Administrar cuentas"
                        if entry_tab == 2
                        else "Registrar consumo"
                        if entry_tab == 1
                        else "Registrar depósito"
                    ),
                    (
                        "Actualiza los datos; el comprobante adjunto se conserva"
                        if editing_deposit
                        else "Agrega cupos mensuales y edita los que ya existen"
                        if entry_tab == 2
                        else "Añade una placa, fecha y monto de consumo"
                        if entry_tab == 1
                        else "Añade el monto y guarda el comprobante en tu respaldo"
                    ),
                    (
                        ft.Icons.DIRECTIONS_CAR
                        if entry_tab == 2
                        else ft.Icons.LOCAL_GAS_STATION
                        if entry_tab == 1
                        else ft.Icons.ADD_CARD
                    ),
                    cancelar_edicion_deposito,
                    icon_bg="#ECFDF5",
                    icon_color="#15803D",
                ),
                entry_tabs,
                ft.Row(
                    visible=entry_tab < 2,
                    alignment=ft.MainAxisAlignment.END,
                    spacing=8,
                    controls=[
                        ft.TextButton(
                            "Cancelar",
                            on_click=cancelar_edicion_deposito,
                        ),
                        ft.Button(
                            (
                                "Guardar cambios"
                                if editing_deposit
                                else "Registrar consumo"
                                if entry_tab == 1
                                else "Guardar depósito"
                            ),
                            icon=ft.Icons.CHECK,
                            on_click=(
                                handle_save_consumption
                                if entry_tab == 1
                                else handle_save_deposit
                            ),
                            style=ft.ButtonStyle(
                                animation_duration=100,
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
                                ref=edit_alias_ref,
                                width=340,
                            ),
                            build_text_field(
                                label="Cupo mensual ($)",
                                value=edit_quota_val,
                                ref=edit_quota_ref,
                                hint_text="0,00",
                                width=340,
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
                                            ref=edit_owner_ref,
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
                                animation_duration=100,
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
            has_img = img_path is not None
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
                                    ft.Row(
                                        spacing=4,
                                        controls=[
                                            ft.Text(
                                                formatear_moneda(dep.amount),
                                                size=15,
                                                weight=ft.FontWeight.W_800,
                                                color="#15803D",
                                            ),
                                            ft.IconButton(
                                                icon=ft.Icons.EDIT_OUTLINED,
                                                icon_size=17,
                                                icon_color="#475569",
                                                tooltip="Editar depósito",
                                                on_click=lambda e, item=dep: abrir_editor_deposito(item),
                                            ),
                                            ft.Container(
                                                width=34,
                                                height=34,
                                                bgcolor="#FEF2F2",
                                                border_radius=ft.BorderRadius.all(9),
                                                content=ft.IconButton(
                                                    icon=ft.Icons.DELETE_OUTLINE,
                                                    icon_size=17,
                                                    icon_color="#B91C1C",
                                                    tooltip="Eliminar depósito",
                                                    on_click=lambda e, item=dep: set_pending_delete_deposit(item),
                                                ),
                                            ),
                                        ],
                                    ),
                                ],
                            ),
                            ft.Text(dep.note, size=12, color="#64748B", visible=bool(dep.note)),
                            ft.Image(
                                src=str(img_path),
                                width=340,
                                height=220,
                                fit=ft.BoxFit.CONTAIN,
                                border_radius=ft.BorderRadius.all(8),
                                error_content=ft.Text(
                                    "No se pudo cargar la imagen.",
                                    size=11,
                                    color="#64748B",
                                ),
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

    confirm_delete_modal = build_modal_surface(
        visible=pending_delete_deposit is not None,
        width=420,
        content=ft.Column(
            tight=True,
            spacing=16,
            controls=[
                build_modal_heading(
                    "Eliminar depósito",
                    "Esta acción no se puede deshacer",
                    ft.Icons.DELETE_OUTLINE,
                    lambda e: set_pending_delete_deposit(None),
                    icon_bg="#FEF2F2",
                    icon_color="#B91C1C",
                ),
                ft.Text(
                    (
                        f"¿Eliminar el depósito del {pending_delete_deposit.date_str} "
                        f"por {formatear_moneda(pending_delete_deposit.amount)} y su comprobante?"
                    )
                    if pending_delete_deposit
                    else "",
                    size=13,
                    color="#334155",
                ),
                ft.Row(
                    alignment=ft.MainAxisAlignment.END,
                    spacing=8,
                    controls=[
                        ft.TextButton(
                            "Cancelar",
                            on_click=lambda e: set_pending_delete_deposit(None),
                        ),
                        ft.Button(
                            "Eliminar",
                            icon=ft.Icons.DELETE_OUTLINE,
                            on_click=confirmar_eliminar_deposito,
                            style=ft.ButtonStyle(
                                animation_duration=100,
                                bgcolor="#B91C1C",
                                color="#FFFFFF",
                                shape=ft.RoundedRectangleBorder(radius=9),
                            ),
                        ),
                    ],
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
                                on_click=dismiss_error,
                                style=ft.ButtonStyle(
                                    animation_duration=100,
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

    loading_overlay = ft.Container(
        expand=True,
        bgcolor="#CCF4F6F8",
        alignment=ft.Alignment(0, 0),
        content=ft.Column(
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=12,
            controls=[
                ft.ProgressRing(),
                ft.Text("Cargando datos de la flota...", color="#334155"),
            ],
        ),
    )

    return ft.Stack(
        expand=True,
        controls=[
            main_dashboard,
            zoom_controls,
            *([loading_overlay] if is_initializing else []),
            *([drop_zone_overlay] if drop_overlay_open else []),
            *([deposit_modal] if deposit_modal_open else []),
            *([edit_account_modal] if edit_plate is not None else []),
            *([preview_modal] if preview_month_data is not None else []),
            *([error_modal] if error_message is not None else []),
            *([confirm_delete_modal] if pending_delete_deposit is not None else []),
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
        hover_color="#140F172A",
        button_theme=ft.ButtonTheme(
            style=ft.ButtonStyle(animation_duration=100),
        ),
        outlined_button_theme=ft.OutlinedButtonTheme(
            style=ft.ButtonStyle(animation_duration=100),
        ),
        text_button_theme=ft.TextButtonTheme(
            style=ft.ButtonStyle(animation_duration=100),
        ),
        icon_button_theme=ft.IconButtonTheme(
            style=ft.ButtonStyle(animation_duration=100),
        ),
    )
    page.render(App)


if __name__ == "__main__":
    #Ejecutar en escritori no en web
    ft.run(main)