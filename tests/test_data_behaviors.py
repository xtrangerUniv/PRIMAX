import re
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook

from engine import (
    calcular_corte_historial,
    construir_modelo_vista,
    distribuir_filas_vehiculos,
)
from excel_io import importar_archivo_excel
from main import parsear_fecha_formulario
from models import AccountConfig, ConsumptionTx, FlotaState, ThirdPartyPayment


class ImportBehaviorTests(unittest.TestCase):
    def test_flow_import_filters_and_deduplicates_using_real_headers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "flow.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "FLUJO PROYECTO"
            sheet.append(["FECHA", "DESCRIPCIÓN", " INGRESOS ", "RESPONSABLE"])
            transaction = [
                datetime(2026, 12, 15),
                "ATIMASA COMBUSTIBLE PRIMAX GSO4448",
                "$118,24",
                "CUENTA PACIFICO",
            ]
            sheet.append(transaction)
            sheet.append([*transaction[:3], "RESPONSABLE DISTINTO"])
            sheet.append([datetime(2026, 12, 14), "PRIMAX MDB4477", None, ""])
            sheet.append([datetime(2026, 12, 13), "OTRO PROVEEDOR", 25, ""])
            workbook.save(path)

            state, counts = importar_archivo_excel(
                path,
                FlotaState(),
                only_sheet="FLUJO PROYECTO",
            )
            repeated_state, repeated_counts = importar_archivo_excel(
                path,
                state,
                only_sheet="FLUJO PROYECTO",
            )

        self.assertEqual(counts["pagos"], 1)
        self.assertEqual(repeated_counts["pagos"], 0)
        self.assertEqual(len(repeated_state.payments), 1)
        self.assertEqual(repeated_state.payments[0].plate, "GSO4448")
        self.assertEqual(repeated_state.payments[0].amount, 118.24)

    def test_primax_import_normalizes_plates_and_keeps_distinct_transactions(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "consumptions.xlsx"
            malformed_path = Path(temp_dir) / "consumptions_bad_dimensions.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.append(
                [
                    "index",
                    "Cod. Autoriz.",
                    "Id Transaccion",
                    "Fecha Controlador",
                    "Monto Despachado",
                    "Patente",
                    "Sitio",
                    "Combustible",
                ]
            )
            first = [
                0,
                "082159285",
                "tx-1",
                "2026/12/14",
                "21,44",
                "MBH6209 - MBH6209",
                "DAULE",
                "EXTRA",
            ]
            sheet.append(first)
            sheet.append(first)
            sheet.append(
                [2, "033146258", "tx-2", "2026/12/13", "20,00", "MBH6209", "NEXUS", "SUPER"]
            )
            sheet.append([None, None, None, None, "2,013.36", None, None, "Total"])
            workbook.save(path)

            with ZipFile(path) as source, ZipFile(
                malformed_path,
                "w",
                compression=ZIP_DEFLATED,
            ) as destination:
                for item in source.infolist():
                    content = source.read(item.filename)
                    if item.filename == "xl/worksheets/sheet1.xml":
                        content, replacements = re.subn(
                            rb'<dimension ref="[^"]+"',
                            b'<dimension ref="A1"',
                            content,
                            count=1,
                        )
                        self.assertEqual(replacements, 1)
                    destination.writestr(item, content)

            initial_state = FlotaState()
            state, counts = importar_archivo_excel(malformed_path, initial_state)

        self.assertEqual(counts["consumos"], 2)
        self.assertEqual(len(state.consumptions), 2)
        self.assertEqual({item.plate for item in state.consumptions}, {"MBH6209"})
        self.assertEqual(len(state.accounts), 1)
        self.assertEqual(initial_state.consumptions, [])
        self.assertEqual(initial_state.accounts, {})


class DashboardModelTests(unittest.TestCase):
    def test_duplicate_payment_identity_does_not_hide_receivable(self):
        today = datetime.now().strftime("%Y-%m-%d")
        current_month = today[:7]
        state = FlotaState(
            accounts={"ABC123": AccountConfig("ABC123")},
            consumptions=[
                ConsumptionTx("tx-1", "ABC123", current_month, today, 100)
            ],
            payments=[
                ThirdPartyPayment(
                    "pay-1",
                    "ABC123",
                    today,
                    30,
                    "PRIMAX ABC123",
                ),
                ThirdPartyPayment(
                    "pay-2",
                    "ABC123",
                    today,
                    30,
                    "  primax   ABC123 ",
                ),
            ],
        )

        model = construir_modelo_vista(state)

        self.assertEqual(model["total_receivable"], 70)
        self.assertEqual(model["debtors_count"], 1)
        account = next(item for item in model["accounts"] if item["plate"] == "ABC123")
        self.assertEqual(account["records"][current_month]["payment"], 30)

    def test_manual_date_accepts_two_digit_and_four_digit_years(self):
        self.assertEqual(
            parsear_fecha_formulario("14/12/26").strftime("%Y-%m-%d"),
            "2026-12-14",
        )
        self.assertEqual(
            parsear_fecha_formulario("14/12/2026").strftime("%Y-%m-%d"),
            "2026-12-14",
        )
        with self.assertRaisesRegex(ValueError, "DD/MM/AA"):
            parsear_fecha_formulario("2026-12-14")

    def test_current_month_is_present_even_without_current_activity(self):
        model = construir_modelo_vista(FlotaState())

        self.assertIn(model["current_ym"], {month["id"] for month in model["months"]})

    def test_vehicle_rows_are_balanced_and_partial_rows_can_be_centered(self):
        expected = {
            1: [1],
            2: [2],
            3: [3],
            4: [2, 2],
            5: [3, 2],
            6: [3, 3],
            7: [3, 2, 2],
            8: [3, 3, 2],
        }
        for count, expected_sizes in expected.items():
            with self.subTest(count=count):
                rows = distribuir_filas_vehiculos([{} for _ in range(count)])
                self.assertEqual([len(row) for row in rows], expected_sizes)

    def test_quota_cards_require_current_month_consumption_and_keep_monthly_payments(self):
        today = datetime.now().strftime("%Y-%m-%d")
        current_month = today[:7]
        state = FlotaState(
            accounts={
                "MBH6209": AccountConfig("MBH6209", monthly_quota=270, is_owner=True),
                "MDB4477": AccountConfig("MDB4477", monthly_quota=200),
                "GTJ1848": AccountConfig("GTJ1848", monthly_quota=150),
                "GSO4448": AccountConfig("GSO4448"),
            },
            consumptions=[
                ConsumptionTx("tx-0", "MBH6209", current_month, today, 150),
                ConsumptionTx("tx-1", "MDB4477", current_month, today, 50),
                ConsumptionTx("tx-2", "GSO4448", current_month, today, 5),
            ],
            payments=[
                ThirdPartyPayment("pay-1", "MDB4477", today, 40),
                ThirdPartyPayment("pay-2", "GTJ1848", today, 10),
            ],
        )

        model = construir_modelo_vista(state)
        account = next(item for item in model["accounts"] if item["plate"] == "MDB4477")
        history = calcular_corte_historial(
            model,
            0,
            len(model["months"]) - 1,
            False,
        )
        payment_only_account = next(
            item for item in history["accounts"] if item["plate"] == "GTJ1848"
        )

        self.assertEqual(
            [item["plate"] for item in model["quota_cards"]],
            ["MBH6209", "MDB4477", "GSO4448"],
        )
        self.assertEqual(account["records"][current_month]["payment"], 40)
        owner_quota_card = next(
            item for item in model["quota_cards"] if item["plate"] == "MBH6209"
        )
        self.assertTrue(owner_quota_card["limited"])
        self.assertTrue(payment_only_account["is_visible"])


if __name__ == "__main__":
    unittest.main()
