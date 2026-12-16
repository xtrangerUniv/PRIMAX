from collections import defaultdict
from datetime import datetime
from models import AccountConfig, CardDeposit, FlotaState, deduplicar_pagos

SPANISH_MONTHS_SHORT = {
    1: "Ene",
    2: "Feb",
    3: "Mar",
    4: "Abr",
    5: "May",
    6: "Jun",
    7: "Jul",
    8: "Ago",
    9: "Sep",
    10: "Oct",
    11: "Nov",
    12: "Dic",
}

SPANISH_MONTHS_FULL = {
    1: "Enero",
    2: "Febrero",
    3: "Marzo",
    4: "Abril",
    5: "Mayo",
    6: "Junio",
    7: "Julio",
    8: "Agosto",
    9: "Septiembre",
    10: "Octubre",
    11: "Noviembre",
    12: "Diciembre",
}


def formatear_moneda(valor: float) -> str:
    signo = "-" if valor < -0.004 else ""
    entero, decimal = f"{abs(valor):.2f}".split(".")
    entero_fmt = f"{int(entero):,}".replace(",", ".")
    return f"{signo}${entero_fmt},{decimal}"


def distribuir_filas_vehiculos(items: list[dict]) -> list[list[dict]]:
    n = len(items)
    if n == 0:
        return []
    row_count = (n + 2) // 3
    base_size, remainder = divmod(n, row_count)
    rows = []
    start = 0
    for row_index in range(row_count):
        size = base_size + (1 if row_index < remainder else 0)
        rows.append(items[start : start + size])
        start += size
    return rows


def _month_distance(current_ym: str, target_ym: str) -> int:
    cy, cm = map(int, current_ym.split("-"))
    ty, tm = map(int, target_ym.split("-"))
    return (cy - ty) * 12 + (cm - tm)


def construir_modelo_vista(state: FlotaState) -> dict:
    current_ym = datetime.now().strftime("%Y-%m")
    month_keys_set = {current_ym}
    consumption_by_month = defaultdict(float)
    consumption_by_plate_month = defaultdict(float)
    deposits_by_month = defaultdict(list)
    payments_by_plate = defaultdict(float)
    payments_by_plate_month = defaultdict(float)

    for c in state.consumptions:
        month_keys_set.add(c.month_key)
        consumption_by_month[c.month_key] += c.amount
        consumption_by_plate_month[(c.plate, c.month_key)] += c.amount
    for d in state.deposits:
        month_keys_set.add(d.month_key)
        deposits_by_month[d.month_key].append(d)
    for payment in deduplicar_pagos(state.payments):
        payment_month = (
            payment.date_str[:7]
            if len(payment.date_str) >= 7 and payment.date_str[4] == "-"
            else current_ym
        )
        month_keys_set.add(payment_month)
        payments_by_plate[payment.plate] += payment.amount
        payments_by_plate_month[(payment.plate, payment_month)] += payment.amount

    month_indices = [
        int(ym[:4]) * 12 + int(ym[5:7]) - 1
        for ym in month_keys_set
    ]
    start_month = min(month_indices)
    end_month = max(month_indices)
    sorted_months = [
        f"{month_index // 12:04d}-{month_index % 12 + 1:02d}"
        for month_index in range(start_month, end_month + 1)
    ]
    cy, cm = map(int, current_ym.split("-"))
    header_period = f"{SPANISH_MONTHS_FULL[cm]} {cy}"

    months_meta = []
    for ym in sorted_months:
        _, m_num = map(int, ym.split("-"))
        diff = _month_distance(current_ym, ym)
        age = "Actual" if diff == 0 else f"Hace {diff}m"
        month_deps = deposits_by_month[ym]
        dep_sum = round(sum(d.amount for d in month_deps), 2)
        spent_sum = round(consumption_by_month[ym], 2)
        months_meta.append(
            {
                "id": ym,
                "label": SPANISH_MONTHS_SHORT[m_num],
                "full": SPANISH_MONTHS_FULL[m_num],
                "age": age,
                "is_current": diff == 0,
                "deposit": dep_sum,
                "deposits_list": month_deps,
                "spent": spent_sum,
            }
        )

    total_deposited = round(sum(d.amount for d in state.deposits), 2)
    total_consumed = round(sum(consumption_by_month.values()), 2)
    card_balance = round(total_deposited - total_consumed, 2)

    all_plates = set(state.accounts.keys())
    for c in state.consumptions:
        all_plates.add(c.plate)
    for p in state.payments:
        all_plates.add(p.plate)

    ordered_plates = sorted(
        all_plates,
        key=lambda pl: (
            0 if state.accounts.get(pl, AccountConfig(pl)).is_owner and pl != "TARJETA" else 1,
            0 if state.accounts.get(pl, AccountConfig(pl)).monthly_quota > 0 else 1,
            pl,
        ),
    )

    accounts_matrix = []
    total_receivable = 0.0
    debtors_summary = []

    for plate in ordered_plates:
        cfg = state.accounts.get(plate, AccountConfig(plate=plate))
        total_paid_pool = round(payments_by_plate[plate], 2)
        remaining_pool = total_paid_pool

        records = {}
        acc_total_consumed = 0.0
        acc_total_paid = 0.0

        for ym in sorted_months:
            m_cons = round(consumption_by_plate_month[(plate, ym)], 2)
            acc_total_consumed = round(acc_total_consumed + m_cons, 2)

            if cfg.is_owner:
                m_paid = m_cons
            else:
                m_paid = round(min(m_cons, remaining_pool), 2)
                remaining_pool = round(max(0.0, remaining_pool - m_paid), 2)

            acc_total_paid = round(acc_total_paid + m_paid, 2)
            records[ym] = {
                "paid": m_paid,
                "total": m_cons,
                "payment": round(payments_by_plate_month[(plate, ym)], 2),
            }

        acc_debt = 0.0 if cfg.is_owner else round(max(0.0, acc_total_consumed - acc_total_paid), 2)
        if acc_debt > 0.009:
            total_receivable = round(total_receivable + acc_debt, 2)
            debtors_summary.append(f"{cfg.display_name} {formatear_moneda(acc_debt)}")

        accounts_matrix.append(
            {
                "plate": plate,
                "name": cfg.display_name,
                "alias": cfg.alias,
                "quota": cfg.monthly_quota,
                "is_owner": cfg.is_owner,
                "records": records,
                "total_consumed": acc_total_consumed,
                "total_paid": acc_total_paid,
                "total_debt": acc_debt,
            }
        )

    remaining_quotas_all = 0.0
    for plate in ordered_plates:
        cfg = state.accounts.get(plate, AccountConfig(plate=plate))
        if cfg.monthly_quota > 0:
            spent_cur = round(consumption_by_plate_month[(plate, current_ym)], 2)
            remaining_quotas_all = round(
                remaining_quotas_all + max(0.0, cfg.monthly_quota - spent_cur),
                2,
            )

    deposit_needed = round(card_balance - remaining_quotas_all, 2)

    quota_cards = []
    for acc in accounts_matrix:
        used_cur = acc["records"][current_ym]["total"]
        if used_cur > 0.009:
            free_cur = round(max(0.0, acc["quota"] - used_cur), 2)
            pct = (
                min(100, int(round((used_cur / acc["quota"]) * 100)))
                if acc["quota"] > 0
                else 0
            )
            quota_cards.append(
                {
                    "plate": acc["plate"],
                    "name": acc["name"],
                    "quota": acc["quota"],
                    "used": used_cur,
                    "free": free_cur,
                    "pct": pct,
                    "limited": acc["quota"] > 0 and card_balance < free_cur,
                    "is_owner": acc["is_owner"],
                }
            )

    oldest_unpaid_idx = len(months_meta)
    for idx, m in enumerate(months_meta):
        ym = m["id"]
        has_debt = any(
            (not acc["is_owner"]) and (acc["records"][ym]["total"] - acc["records"][ym]["paid"] > 0.009)
            for acc in accounts_matrix
        )
        if has_debt and idx < oldest_unpaid_idx:
            oldest_unpaid_idx = idx

    if len(months_meta) <= 3:
        window_size = len(months_meta)
    elif oldest_unpaid_idx < len(months_meta) - 3:
        window_size = len(months_meta) - oldest_unpaid_idx
    else:
        window_size = 3

    return {
        "current_ym": current_ym,
        "current_month_short": SPANISH_MONTHS_SHORT[cm],
        "header_period": header_period,
        "card_balance": card_balance,
        "total_deposited": total_deposited,
        "total_consumed": total_consumed,
        "remaining_quotas": remaining_quotas_all,
        "deposit_needed": deposit_needed,
        "total_receivable": total_receivable,
        "debtors_text": " · ".join(debtors_summary) if debtors_summary else "Sin deudas pendientes",
        "debtors_count": len(debtors_summary),
        "quota_cards": quota_cards,
        "quota_rows": distribuir_filas_vehiculos(quota_cards),
        "months": months_meta,
        "accounts": accounts_matrix,
        "window_size": window_size,
    }


def calcular_corte_historial(
    model: dict,
    live_start_idx: int,
    live_end_idx: int,
    only_debt: bool,
) -> dict:
    months = model["months"]
    accounts = model["accounts"]
    has_earlier = live_start_idx > 0
    first_visible = months[live_start_idx]
    cutoff_month = months[live_end_idx]

    computed_accounts = []
    for acc in accounts:
        prev_paid = 0.0
        prev_total = 0.0
        for i in range(live_start_idx):
            ym = months[i]["id"]
            prev_paid += acc["records"][ym]["paid"]
            prev_total += acc["records"][ym]["total"]

        bal_paid = 0.0
        bal_total = 0.0
        window_total = 0.0
        window_payment = 0.0
        for i in range(live_end_idx + 1):
            ym = months[i]["id"]
            bal_paid += acc["records"][ym]["paid"]
            bal_total += acc["records"][ym]["total"]
            if i >= live_start_idx:
                window_total += acc["records"][ym]["total"]
                window_payment += acc["records"][ym]["payment"]

        bal_debt = 0.0 if acc["is_owner"] else round(max(0.0, bal_total - bal_paid), 2)
        has_activity = (
            bal_debt > 0.009
            or window_total > 0.009
            or window_payment > 0.009
            or (live_start_idx == 0 and bal_total > 0.009)
        )
        is_visible = (bal_debt > 0.009) if only_debt else has_activity

        computed_accounts.append(
            {
                **acc,
                "prev_paid": round(prev_paid, 2),
                "prev_total": round(prev_total, 2),
                "bal_paid": round(bal_paid, 2),
                "bal_total": round(bal_total, 2),
                "bal_debt": bal_debt,
                "is_visible": is_visible,
            }
        )

    prev_spent = round(sum(months[i]["spent"] for i in range(live_start_idx)), 2)
    prev_deposit = round(sum(months[i]["deposit"] for i in range(live_start_idx)), 2)
    bal_spent = round(sum(months[i]["spent"] for i in range(live_end_idx + 1)), 2)
    bal_deposit = round(sum(months[i]["deposit"] for i in range(live_end_idx + 1)), 2)

    return {
        "has_earlier": has_earlier,
        "first_visible_label": first_visible["label"],
        "cutoff_label": cutoff_month["label"],
        "cutoff_is_current": cutoff_month["id"] == model["current_ym"],
        "accounts": computed_accounts,
        "prev_spent": prev_spent,
        "prev_deposit": prev_deposit,
        "bal_spent": bal_spent,
        "bal_deposit": bal_deposit,
    }