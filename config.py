from pathlib import Path


DEFAULT_CLOUD_DIR = Path(
    r"C:\Users\User\OneDrive - MITE GUZMAN TITO ALFONSO\BD Programas\nube_primax"
)
REAL_FLUJO_XLSX = Path(
    r"C:\Users\User\OneDrive - MITE GUZMAN TITO ALFONSO\CIA LTDA\MP-S1 Administración Financiera\PR-S11 Información Financiera\RE-REGISTROS S11\RE-S11.01 FLUJO FM 2026.xlsx"
)


def obtener_carpeta_nube() -> Path:
    DEFAULT_CLOUD_DIR.mkdir(parents=True, exist_ok=True)
    return DEFAULT_CLOUD_DIR
