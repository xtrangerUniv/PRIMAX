import json
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
LOCAL_CONFIG_PATH = APP_DIR / "local_config.json"
DEFAULT_CLOUD_DIR = APP_DIR / "nube_primax_local"
SAMPLE_CONSUMOS_XLSX = APP_DIR / "consumos_primax_ejemplo.xlsx"
SAMPLE_DEPOSITOS_XLSX = APP_DIR / "depositos_movimientos_ejemplo.xlsx"


def obtener_carpeta_nube() -> Path:
    if LOCAL_CONFIG_PATH.exists():
        try:
            data = json.loads(LOCAL_CONFIG_PATH.read_text(encoding="utf-8"))
            ruta = Path(data.get("cloud_dir", "")).expanduser()
            if str(ruta).strip():
                ruta.mkdir(parents=True, exist_ok=True)
                return ruta
        except Exception:
            pass
    DEFAULT_CLOUD_DIR.mkdir(parents=True, exist_ok=True)
    return DEFAULT_CLOUD_DIR


def guardar_carpeta_nube(nueva_ruta: str) -> Path:
    ruta = Path(nueva_ruta).expanduser().resolve()
    ruta.mkdir(parents=True, exist_ok=True)
    LOCAL_CONFIG_PATH.write_text(
        json.dumps({"cloud_dir": str(ruta)}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return ruta