import unittest

from ui_components import (
    _history_range_for_drag,
    _history_window_bounds,
    build_history_month_columns,
)


class HistoryNavigationTests(unittest.TestCase):
    def test_drag_changes_month_at_half_slot_threshold(self):
        self.assertEqual(
            _history_range_for_drag(17, 49, 20, 3, 100, 19),
            (17, 19),
        )
        self.assertEqual(
            _history_range_for_drag(17, 51, 20, 3, 100, 19),
            (16, 18),
        )

    def test_dragging_right_selects_older_months(self):
        self.assertEqual(
            _history_range_for_drag(
                start_idx=17,
                pixel_offset=100,
                month_count=20,
                window_size=3,
                slot_width=100,
                max_end_idx=19,
            ),
            (16, 18),
        )

    def test_drag_range_stays_within_available_months(self):
        self.assertEqual(
            _history_range_for_drag(
                start_idx=0,
                pixel_offset=500,
                month_count=20,
                window_size=3,
                slot_width=100,
                max_end_idx=19,
            ),
            (0, 2),
        )
        self.assertEqual(
            _history_range_for_drag(
                start_idx=17,
                pixel_offset=-500,
                month_count=20,
                window_size=3,
                slot_width=100,
                max_end_idx=19,
            ),
            (17, 19),
        )

    def test_rendered_months_are_limited_to_visible_window_and_overscan(self):
        self.assertEqual(_history_window_bounds(20, 10, 3), (9, 14))
        self.assertEqual(_history_window_bounds(20, 0, 3), (0, 4))
        self.assertEqual(_history_window_bounds(20, 17, 3), (16, 20))

    def test_month_columns_omit_accounts_that_are_not_visible(self):
        record = {"total": 0, "paid": 0, "payment": 0}
        month = {
            "id": "2026-12",
            "label": "Dic",
            "age": "Actual",
            "is_current": True,
            "deposit": 0,
            "deposits_list": [],
            "spent": 0,
        }
        accounts = [
            {"is_visible": False, "is_owner": False, "records": {"2026-12": record}},
            {"is_visible": True, "is_owner": False, "records": {"2026-12": record}},
        ]

        columns = build_history_month_columns(
            [month],
            accounts,
            only_debt=False,
            slot_width=100,
            history_row_height=20,
            animation=None,
            on_deposit_click=lambda _: None,
        )

        self.assertEqual(len(columns[0].content.controls), 3)


if __name__ == "__main__":
    unittest.main()
