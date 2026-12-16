import csv
import hashlib
import re
import unicodedata
from datetime import date, datetime
from itertools import chain
from pathlib import Path
from collections.abc import Iterator
from openpyxl import Workbook, load_workbook
from models import (
    AccountConfig,
    CardDeposit,
    ConsumptionTx,
    FlotaState,
    ThirdPartyPayment,
    deduplicar_pagos,
    identidad_pago,
)

PRIMAX_COLUMNS = [
    "Cod. Autoriz.",
    "Id Transaccion",
    "Número OC",
    "SubCuenta",
    "Fecha Controlador",
    "Hora",
    "Sitio",
    "Estado",
    "Num. Trans.",
    "Numero de Comprobante",
    "Combustible",
    "Volumen Despachado",
    "Precio unitario Despachado",
    "Monto Despachado",
    "Precio unitario de Contrato",
    "Monto de Contrato",
    "Totalizador Inicial",
    "Totalizador Final",
    "Identificación",
    "Subcuenta Secundaria",
    "Identificador Secundario",
    "Turno",
    "Compañía",
    "Contrato",
    "Flota",
    "Id Conductor",
    "Id Vehiculo",
    "Odometro",
    "Horas de Motor",
    "Miscelaneos",
    "Codigo Vehiculo",
    "Patente",
    "Codigo Conductor",
    "Nombre",
    "Apellidos",
    "Fecha Suscriptor",
    "Zona Horaria Suscriptor",
    "Fecha Host",
    "Fecha Sitio",
    "ID Contribuyente",
    "Surtidor",
    "Locacion Inicial Latitud",
    "Locacion Inicial Longitud",
    "Locacion Inicial Elevacion",
    "Día/Hora GPS",
    "Antigüedad GPS",
    "Numero de Comprobante ERP",
    "Tipo de transacción",
    "SKUs",
    "Fast Track Numero de Orden",
]


def _parse_float(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace("$", "").replace(" ", "")
    if not text or text == "-":
        return None
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def _parse_date(value) -> tuple[str, str]:
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d"), value.strftime("%Y-%m")
    raw = str(value or "").strip()
    if not raw:
        raise ValueError("Se encontró un registro sin fecha válida.")
    date_part = raw.split(" ")[0].replace("/", "-")
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%Y-%m-%dT%H:%M:%S"):
        try:
            dt = datetime.strptime(date_part, fmt)
            return dt.strftime("%Y-%m-%d"), dt.strftime("%Y-%m")
        except ValueError:
            continue
    raise ValueError(f"Formato de fecha no reconocido: {raw}")


def _extract_plate_from_primax_desc(description: str) -> str:
    upper = description.upper()
    match_after = re.search(r"PRIMAX\s+([A-Z]{2,3}-?\d{3,4})", upper)
    if match_after:
        return match_after.group(1).replace("-", "")
    match_any = re.search(r"\b([A-Z]{3}-?\d{3,4})\b", upper)
    if match_any:
        return match_any.group(1).replace("-", "")
    if "TITO" in upper:
        return "MDB4477"
    if "KAREN" in upper:
        return "GTJ1848"
    if "MAFER" in upper:
        return "GSO4448"
    return "TARJETA"


def _normalize_header(value) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(text.strip().lower().split())


def _stable_cell(value) -> str:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return "" if value is None else str(value).strip()


def _make_hash(*parts: str) -> str:
    joined = "|".join(_stable_cell(part) for part in parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def _normalize_plate(value) -> str:
    plate = str(value or "").strip().upper()
    plate = re.split(r"\s+-\s+", plate, maxsplit=1)[0]
    return re.sub(r"[\s-]+", "", plate)


def crear_excels_ejemplo_si_no_existen(
    consumos_path: Path,
    depositos_path: Path,
) -> None:
    if not consumos_path.exists():
        wb = Workbook()
        ws = wb.active
        ws.title = "Consumos_PRIMAX"
        ws.append(PRIMAX_COLUMNS)

        sample_rows = [
            ("082159285", "c142ef4b-fad7-4f68-9c72-2671409276e9", "MBH6209", "2026/12/14", "16:57:30", "E/S DAULE 2", "EXTRA CON ETANOL PRIMAX", 6.959, 3.081, 21.44, "JAVIER"),
            ("033146258", "c5345909-ebc9-470b-8523-aa0971bdd890", "MDB4477", "2026/12/13", "16:50:32", "E/S NEXUS", "SUPER PREMIUM 95 PRIMAX", 4.082, 4.899, 20.00, "TITO MITE"),
            ("032621193", "52e3ce63-601b-4273-869c-898a40c9e5da", "MBH6209", "2026/12/13", "11:25:51", "E/S SAN RAFAEL", "GAS EXTRA PRIMAX", 14.605, 3.081, 45.00, "JAVIER SIMBANA"),
            ("032621194", "tx-dic-skc-03", "MBH6209", "2026/12/05", "09:10:00", "E/S DAULE 2", "GAS EXTRA PRIMAX", 51.275, 3.081, 157.98, "JAVIER SIMBANA"),
            ("032621195", "tx-dic-tito-02", "MDB4477", "2026/12/04", "14:20:00", "E/S NEXUS", "SUPER PREMIUM 95 PRIMAX", 10.935, 4.899, 53.57, "TITO MITE"),
            ("032621196", "tx-nov-skc-01", "MBH6209", "2026/11/18", "10:15:00", "E/S DAULE 2", "GAS EXTRA PRIMAX", 73.898, 3.081, 227.68, "JAVIER SIMBANA"),
            ("032621197", "tx-nov-tito-01", "MDB4477", "2026/11/21", "17:40:00", "E/S NEXUS", "SUPER PREMIUM 95 PRIMAX", 26.064, 4.899, 127.69, "TITO MITE"),
            ("032621198", "tx-oct-skc-01", "MBH6209", "2026/10/19", "08:30:00", "E/S DAULE 2", "GAS EXTRA PRIMAX", 79.192, 3.081, 243.99, "JAVIER SIMBANA"),
            ("032621199", "tx-oct-tito-01", "MDB4477", "2026/10/14", "15:12:00", "E/S NEXUS", "SUPER PREMIUM 95 PRIMAX", 10.200, 4.899, 49.97, "TITO MITE"),
            ("032621200", "tx-oct-karen-01", "GTJ1848", "2026/10/11", "12:05:00", "E/S CEIBOS", "GAS EXTRA PRIMAX", 12.658, 3.081, 39.00, "KAREN"),
            ("032621201", "tx-sep-skc-01", "MBH6209", "2026/09/20", "11:00:00", "E/S DAULE 2", "GAS EXTRA PRIMAX", 47.037, 3.081, 144.92, "JAVIER SIMBANA"),
            ("032621202", "tx-sep-tito-01", "MDB4477", "2026/09/16", "16:22:00", "E/S NEXUS", "SUPER PREMIUM 95 PRIMAX", 26.552, 4.899, 130.08, "TITO MITE"),
            ("032621203", "tx-sep-karen-01", "GTJ1848", "2026/09/09", "09:45:00", "E/S CEIBOS", "GAS EXTRA PRIMAX", 5.764, 3.081, 17.76, "KAREN"),
            ("032621204", "tx-ago-skc-01", "MBH6209", "2026/08/25", "13:10:00", "E/S DAULE 2", "GAS EXTRA PRIMAX", 87.634, 3.081, 270.00, "JAVIER SIMBANA"),
            ("032621205", "tx-ago-tito-01", "MDB4477", "2026/08/19", "18:05:00", "E/S NEXUS", "SUPER PREMIUM 95 PRIMAX", 20.412, 4.899, 100.00, "TITO MITE"),
            ("032621206", "tx-ago-mafer-01", "GSO4448", "2026/08/12", "10:50:00", "E/S ALBORADA", "GAS EXTRA PRIMAX", 38.377, 3.081, 118.24, "MAFER"),
            ("032621207", "tx-ago-karen-01", "GTJ1848", "2026/08/07", "14:30:00", "E/S CEIBOS", "GAS EXTRA PRIMAX", 10.295, 3.081, 31.72, "KAREN"),
            ("032621208", "tx-jul-skc-01", "MBH6209", "2026/07/22", "11:40:00", "E/S DAULE 2", "GAS EXTRA PRIMAX", 62.603, 3.081, 192.88, "JAVIER SIMBANA"),
            ("032621209", "tx-jul-tarj-01", "TARJETA", "2026/07/05", "08:00:00", "EMISION TARJETA", "CARGO TARJETA PRIMAX", 1.000, 19.52, 19.52, "SKC"),
        ]

        for auth, tx_id, plate, dt, tm, site, fuel, vol, price, amt, driver in sample_rows:
            row = [""] * len(PRIMAX_COLUMNS)
            row[0] = auth
            row[1] = tx_id
            row[2] = f"12-{auth}"
            row[3] = f"{plate} - {plate}"
            row[4] = dt
            row[5] = tm
            row[6] = site
            row[7] = "Guayas"
            row[8] = f"8FHEPOS - {auth}"
            row[9] = f"12-{auth}"
            row[10] = fuel
            row[11] = vol
            row[12] = price
            row[13] = amt
            row[14] = price
            row[15] = amt
            row[16] = 0.0
            row[17] = 0.0
            row[18] = "Primax Card Plus Original"
            row[22] = "SKC INGENIERIA C.LTDA."
            row[23] = "5000020479"
            row[24] = "FLOTA SKC INGENIERIA C LTDA"
            row[25] = driver
            row[26] = plate
            row[30] = plate
            row[31] = plate
            row[39] = "0991331859001"
            row[47] = "Finalizacion de Venta"
            ws.append(row)

        wb.save(consumos_path)

    if not depositos_path.exists():
        wb = Workbook()
        ws_bank = wb.active
        ws_bank.title = "Movimientos_Banco"
        ws_bank.append(["Fecha", "Descripcion", "Egresos", "Ingresos", "Cuenta", "Area"])
        ws_bank.append(["2026/08/21", "Combustible TR PRIMAX GSO4448", "", 118.24, "CUENTA PACIFICO", ""])
        ws_bank.append(["2026/08/28", "Combustible TR PRIMAX MDB4477", "", 100.00, "CUENTA PACIFICO", ""])
        ws_bank.append(["2026/09/25", "Combustible TR PRIMAX GTJ1848", "", 49.48, "TITO JAVIER", "VENTAS"])
        ws_bank.append(["2026/10/18", "Combustible TR PRIMAX MDB4477", "", 130.08, "CUENTA PACIFICO", "VENTAS"])
        ws_bank.append(["2026/10/27", "Combustible TR PRIMAX MDB4477", "", 49.97, "CUENTA PACIFICO", "VENTAS"])
        ws_bank.append(["2026/10/29", "Pago Proveedor Varios", 250.00, "", "CUENTA PACIFICO", "OBRAS"])

        ws_dep = wb.create_sheet("Depositos_PRIMAX")
        ws_dep.append(["Fecha", "Monto", "Nota"])
        ws_dep.append(["2026/07/02", 330.00, "Recarga inicial julio"])
        ws_dep.append(["2026/08/03", 482.88, "Recarga agosto"])
        ws_dep.append(["2026/09/02", 500.00, "Recarga septiembre"])
        ws_dep.append(["2026/10/03", 720.00, "Recarga octubre"])

        wb.save(depositos_path)


def _iter_rows_from_file(
    ruta: Path,
    only_sheet: str | None = None,
) -> Iterator[tuple[str, Iterator]]:
    ext = ruta.suffix.lower()
    if ext == ".csv":
        with open(ruta, "r", encoding="utf-8-sig", newline="") as f:
            sample = f.read(2048)
            f.seek(0)
            delimiter = ";" if sample.count(";") > sample.count(",") else ","
            yield "CSV", iter(csv.reader(f, delimiter=delimiter))
        return
    if ext == ".xls":
        raise ValueError("El formato .xls antiguo no es compatible. Guarda el archivo como .xlsx o .csv.")
    if ext in (".xlsx", ".xlsm"):
        wb = load_workbook(ruta, data_only=True, read_only=True)
        try:
            for name in wb.sheetnames:
                if only_sheet and _normalize_header(name) != _normalize_header(only_sheet):
                    continue
                worksheet = wb[name]
                worksheet.reset_dimensions()
                yield name, iter(worksheet.iter_rows(values_only=True))
        finally:
            wb.close()
        return
    raise ValueError(f"Extensión no soportada ({ext}). Usa archivos .xlsx, .xlsm o .csv.")


def importar_archivo_excel(
    ruta: Path,
    estado: FlotaState,
    only_sheet: str | None = None,
) -> tuple[FlotaState, dict[str, int]]:
    if not ruta.exists():
        raise ValueError(f"No se encontró el archivo: {ruta.name}")

    estado = FlotaState(
        accounts=dict(estado.accounts),
        consumptions=list(estado.consumptions),
        payments=deduplicar_pagos(estado.payments),
        deposits=list(estado.deposits),
    )
    sheets = _iter_rows_from_file(ruta, only_sheet)
    existing_tx_ids = {c.tx_id for c in estado.consumptions}
    existing_pay_ids = {p.pay_id for p in estado.payments}
    existing_payment_keys = {
        identidad_pago(payment) for payment in estado.payments
    }
    existing_dep_ids = {d.deposit_id for d in estado.deposits}

    added_consumptions = 0
    added_payments = 0
    added_deposits = 0
    recognized_any_schema = False

    for sheet_name, rows in sheets:
        prefix = []
        rows_iter = iter(rows)
        for row in rows_iter:
            if any(cell is not None and str(cell).strip() != "" for cell in row):
                prefix.append(list(row))
            if len(prefix) >= 10:
                break
        if len(prefix) < 2:
            continue

        header_idx = None
        for idx, row in enumerate(prefix):
            joined = " ".join(_normalize_header(c) for c in row)
            if any(k in joined for k in ("monto despachado", "descripcion", "ingresos", "monto")):
                header_idx = idx
                break
        if header_idx is None:
            continue

        headers_lower = [_normalize_header(c) for c in prefix[header_idx]]
        data_rows = chain(prefix[header_idx + 1 :], rows_iter)

        if "monto despachado" in headers_lower and "fecha controlador" in headers_lower:
            recognized_any_schema = True
            idx_amt = headers_lower.index("monto despachado")
            idx_date = headers_lower.index("fecha controlador")
            idx_plate = headers_lower.index("patente") if "patente" in headers_lower else -1
            idx_sub = headers_lower.index("subcuenta") if "subcuenta" in headers_lower else -1
            idx_tx = headers_lower.index("id transaccion") if "id transaccion" in headers_lower else -1
            idx_site = headers_lower.index("sitio") if "sitio" in headers_lower else -1
            idx_fuel = headers_lower.index("combustible") if "combustible" in headers_lower else -1

            for r in data_rows:
                amt = _parse_float(r[idx_amt] if idx_amt < len(r) else None)
                if amt is None or amt <= 0:
                    continue
                raw_tx = str(r[idx_tx]).strip() if (idx_tx >= 0 and idx_tx < len(r) and r[idx_tx]) else ""
                raw_date = r[idx_date] if idx_date < len(r) else None
                if not raw_tx and not raw_date:
                    continue
                date_str, month_key = _parse_date(raw_date)
                plate = ""
                if idx_plate >= 0 and idx_plate < len(r) and r[idx_plate]:
                    plate = _normalize_plate(r[idx_plate])
                elif idx_sub >= 0 and idx_sub < len(r) and r[idx_sub]:
                    plate = _normalize_plate(r[idx_sub])
                if not plate:
                    plate = "TARJETA"

                tx_id = raw_tx or _make_hash(*r)

                if plate not in estado.accounts:
                    estado.accounts[plate] = AccountConfig(plate=plate)

                if tx_id not in existing_tx_ids:
                    existing_tx_ids.add(tx_id)
                    estado.consumptions.append(
                        ConsumptionTx(
                            tx_id=tx_id,
                            plate=plate,
                            month_key=month_key,
                            date_str=date_str,
                            amount=round(amt, 2),
                            site=str(r[idx_site]).strip() if (idx_site >= 0 and idx_site < len(r) and r[idx_site]) else "",
                            fuel=str(r[idx_fuel]).strip() if (idx_fuel >= 0 and idx_fuel < len(r) and r[idx_fuel]) else "",
                        )
                    )
                    added_consumptions += 1

        elif "descripcion" in headers_lower and "ingresos" in headers_lower:
            recognized_any_schema = True
            idx_desc = headers_lower.index("descripcion")
            idx_inc = headers_lower.index("ingresos")
            idx_date = headers_lower.index("fecha") if "fecha" in headers_lower else -1
            idx_cta = headers_lower.index("cuenta") if "cuenta" in headers_lower else -1

            for r in data_rows:
                desc = str(r[idx_desc] if idx_desc < len(r) else "").strip()
                inc = _parse_float(r[idx_inc] if idx_inc < len(r) else None)
                if "PRIMAX" not in desc.upper():
                    continue
                if inc is None or inc <= 0:
                    continue

                raw_date = r[idx_date] if idx_date >= 0 and idx_date < len(r) else None
                if not raw_date:
                    continue
                date_str, _ = _parse_date(raw_date)

                plate = _extract_plate_from_primax_desc(desc)
                ref = str(r[idx_cta]).strip() if (idx_cta >= 0 and idx_cta < len(r) and r[idx_cta]) else desc
                pay_id = _make_hash("PAY", *r)
                payment = ThirdPartyPayment(
                    pay_id=pay_id,
                    plate=plate,
                    date_str=date_str,
                    amount=round(inc, 2),
                    reference=ref,
                )
                payment_key = identidad_pago(payment)

                if plate not in estado.accounts:
                    estado.accounts[plate] = AccountConfig(plate=plate)

                if (
                    pay_id not in existing_pay_ids
                    and payment_key not in existing_payment_keys
                ):
                    existing_pay_ids.add(pay_id)
                    existing_payment_keys.add(payment_key)
                    estado.payments.append(payment)
                    added_payments += 1

        elif "monto" in headers_lower and "fecha" in headers_lower:
            recognized_any_schema = True
            idx_date = headers_lower.index("fecha")
            idx_amt = headers_lower.index("monto")
            idx_note = headers_lower.index("nota") if "nota" in headers_lower else -1

            for r in data_rows:
                amt = _parse_float(r[idx_amt] if idx_amt < len(r) else None)
                if amt is None or amt <= 0:
                    continue
                raw_date = r[idx_date] if idx_date < len(r) else None
                if not raw_date:
                    continue
                date_str, month_key = _parse_date(raw_date)
                note = str(r[idx_note]).strip() if (idx_note >= 0 and idx_note < len(r) and r[idx_note]) else ""
                dep_id = _make_hash("DEP", *r)

                if dep_id not in existing_dep_ids:
                    existing_dep_ids.add(dep_id)
                    estado.deposits.append(
                        CardDeposit(
                            deposit_id=dep_id,
                            date_str=date_str,
                            month_key=month_key,
                            amount=round(amt, 2),
                            note=note,
                        )
                    )
                    added_deposits += 1

    if not recognized_any_schema:
        raise ValueError(
            "El archivo no coincide con el formato de consumos PRIMAX, movimientos bancarios ni depósitos."
        )

    return estado, {
        "consumos": added_consumptions,
        "pagos": added_payments,
        "depositos": added_deposits,
    }