import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from PIL import Image
from models import (
    AccountConfig,
    CardDeposit,
    ConsumptionTx,
    FlotaState,
    ThirdPartyPayment,
    deduplicar_pagos,
)


def ruta_json_estado(cloud_dir: Path) -> Path:
    return cloud_dir / "estado_primax.json"


def guardar_estado_atomico(cloud_dir: Path, state: FlotaState) -> Path:
    cloud_dir.mkdir(parents=True, exist_ok=True)
    destino = ruta_json_estado(cloud_dir)
    payload = {
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "accounts": {
            plate: {
                "plate": acc.plate,
                "alias": acc.alias,
                "monthly_quota": acc.monthly_quota,
                "is_owner": acc.is_owner,
            }
            for plate, acc in state.accounts.items()
        },
        "consumptions": [
            {
                "tx_id": c.tx_id,
                "plate": c.plate,
                "month_key": c.month_key,
                "date_str": c.date_str,
                "amount": c.amount,
                "site": c.site,
                "fuel": c.fuel,
            }
            for c in state.consumptions
        ],
        "payments": [
            {
                "pay_id": p.pay_id,
                "plate": p.plate,
                "date_str": p.date_str,
                "amount": p.amount,
                "reference": p.reference,
            }
            for p in state.payments
        ],
        "deposits": [
            {
                "deposit_id": d.deposit_id,
                "date_str": d.date_str,
                "month_key": d.month_key,
                "amount": d.amount,
                "receipt_rel_path": d.receipt_rel_path,
                "note": d.note,
            }
            for d in state.deposits
        ],
    }

    descriptor, ruta_temporal = tempfile.mkstemp(
        dir=str(cloud_dir),
        prefix=".tmp_primax_",
        suffix=".json",
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            json.dump(payload, archivo, ensure_ascii=False, indent=2)
            archivo.flush()
            os.fsync(archivo.fileno())
        os.replace(ruta_temporal, destino)
    except Exception:
        if os.path.exists(ruta_temporal):
            os.remove(ruta_temporal)
        raise
    return destino


def cargar_estado(cloud_dir: Path) -> FlotaState | None:
    destino = ruta_json_estado(cloud_dir)
    if not destino.exists():
        return None
    raw = json.loads(destino.read_text(encoding="utf-8"))
    accounts = {
        plate: AccountConfig(
            plate=item["plate"],
            alias=item.get("alias", ""),
            monthly_quota=float(item.get("monthly_quota", 0.0)),
            is_owner=bool(item.get("is_owner", False)),
        )
        for plate, item in raw.get("accounts", {}).items()
    }
    consumptions = [
        ConsumptionTx(
            tx_id=item["tx_id"],
            plate=item["plate"],
            month_key=item["month_key"],
            date_str=item["date_str"],
            amount=float(item["amount"]),
            site=item.get("site", ""),
            fuel=item.get("fuel", ""),
        )
        for item in raw.get("consumptions", [])
    ]
    payments = deduplicar_pagos([
        ThirdPartyPayment(
            pay_id=item["pay_id"],
            plate=item["plate"],
            date_str=item["date_str"],
            amount=float(item["amount"]),
            reference=item.get("reference", ""),
        )
        for item in raw.get("payments", [])
    ])
    deposits = [
        CardDeposit(
            deposit_id=item["deposit_id"],
            date_str=item["date_str"],
            month_key=item["month_key"],
            amount=float(item["amount"]),
            receipt_rel_path=item.get("receipt_rel_path", ""),
            note=item.get("note", ""),
        )
        for item in raw.get("deposits", [])
    ]
    return FlotaState(
        accounts=accounts,
        consumptions=consumptions,
        payments=payments,
        deposits=deposits,
    )


def comprimir_comprobante_jpg(
    origen_imagen: str,
    cloud_dir: Path,
    deposit_id: str,
    max_lado: int = 1000,
    calidad: int = 72,
) -> str:
    carpeta_comprobantes = cloud_dir / "comprobantes"
    carpeta_comprobantes.mkdir(parents=True, exist_ok=True)
    nombre_archivo = f"dep_{deposit_id}.jpg"
    destino = carpeta_comprobantes / nombre_archivo

    with Image.open(origen_imagen) as img:
        if img.mode in ("RGBA", "LA", "P"):
            fondo = Image.new("RGB", img.size, (255, 255, 255))
            if img.mode == "P":
                img = img.convert("RGBA")
            fondo.paste(img, mask=img.split()[-1] if img.mode == "RGBA" else None)
            img = fondo
        elif img.mode != "RGB":
            img = img.convert("RGB")

        ancho, alto = img.size
        mayor = max(ancho, alto)
        if mayor > max_lado:
            escala = max_lado / float(mayor)
            nuevo_tam = (max(1, int(ancho * escala)), max(1, int(alto * escala)))
            img = img.resize(nuevo_tam, Image.Resampling.LANCZOS)

        img.save(destino, format="JPEG", quality=calidad, optimize=True, progressive=True)

    return f"comprobantes/{nombre_archivo}"