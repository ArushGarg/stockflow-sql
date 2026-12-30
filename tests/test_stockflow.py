"""Unit and integration tests for StockFlow SQL using an in-memory SQLite DB."""

import tempfile
import unittest
from pathlib import Path

from stockflow.database import Database
from stockflow.exceptions import (
    DuplicateEntityError,
    EntityNotFoundError,
    InsufficientStockError,
    ValidationError,
)
from stockflow.models import OrderItemRequest
from stockflow.seed import seed_database
from stockflow.services import AnalyticsService, InventoryService, OrderService


class StockFlowTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.db = Database(":memory:")
        seed_database(self.db)
        self.inventory = InventoryService(self.db)
        self.orders = OrderService(self.db)
        self.analytics = AnalyticsService(self.db)

    def tearDown(self) -> None:
        self.db.close()

    def test_seed_is_idempotent(self) -> None:
        initial_count = len(self.inventory.list_products())
        seed_database(self.db)
        self.assertEqual(len(self.inventory.list_products()), initial_count)

    def test_add_and_filter_product(self) -> None:
        product = self.inventory.add_product(
            sku="EL-999",
            name="Webcam HD",
            category_name="Electronics",
            supplier_name="Nova Peripherals",
            unit_price=2499.00,
            stock_qty=12,
            reorder_level=5,
        )
        self.assertEqual(product.sku, "EL-999")
        matches = self.inventory.list_products(search="webcam")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].name, "Webcam HD")

    def test_duplicate_sku_raises(self) -> None:
        with self.assertRaises(DuplicateEntityError):
            self.inventory.add_product(
                sku="EL-101",
                name="Duplicate Keyboard",
                category_name="Electronics",
                supplier_name="Nova Peripherals",
                unit_price=1000.00,
                stock_qty=5,
            )

    def test_place_order_deducts_stock_and_merges_duplicate_skus(self) -> None:
        before = {p.sku: p.stock_qty for p in self.inventory.list_products()}
        order = self.orders.place_order(
            "aarav.mehta@example.com",
            [OrderItemRequest("EL-101", 1), OrderItemRequest("EL-101", 2)],
        )
        self.assertEqual(order.status, "CONFIRMED")
        self.assertEqual(len(order.items), 1)
        self.assertEqual(order.items[0].quantity, 3)

        after = {p.sku: p.stock_qty for p in self.inventory.list_products()}
        self.assertEqual(after["EL-101"], before["EL-101"] - 3)

    def test_insufficient_stock_rolls_back_atomically(self) -> None:
        before = {p.sku: p.stock_qty for p in self.inventory.list_products()}
        before_orders = len(self.orders.list_orders())

        with self.assertRaises(InsufficientStockError):
            self.orders.place_order(
                "aarav.mehta@example.com",
                [OrderItemRequest("EL-101", 1), OrderItemRequest("NW-302", 999)],
            )

        after = {p.sku: p.stock_qty for p in self.inventory.list_products()}
        self.assertEqual(after["EL-101"], before["EL-101"])
        self.assertEqual(len(self.orders.list_orders()), before_orders)

    def test_cancel_order_restores_stock(self) -> None:
        before = {p.sku: p.stock_qty for p in self.inventory.list_products()}
        order = self.orders.place_order(
            "priya.sharma@example.com",
            [OrderItemRequest("ST-202", 2)],
        )
        cancelled = self.orders.cancel_order(order.id)
        self.assertEqual(cancelled.status, "CANCELLED")

        after = {p.sku: p.stock_qty for p in self.inventory.list_products()}
        self.assertEqual(after["ST-202"], before["ST-202"])

        with self.assertRaises(ValidationError):
            self.orders.cancel_order(order.id)

    def test_priority_reorder_queue_is_sorted_by_shortfall(self) -> None:
        queue = self.inventory.get_priority_reorder_queue()
        self.assertGreater(len(queue), 0)
        shortfalls = [p.shortfall for p in queue]
        self.assertEqual(shortfalls, sorted(shortfalls, reverse=True))

    def test_analytics_queries_return_expected_shape(self) -> None:
        summary = self.analytics.summary()
        self.assertEqual(len(summary["revenue_by_category"]), 4)
        self.assertGreater(summary["revenue_by_category"][0]["total_revenue"], 0)
        self.assertGreater(len(summary["top_customers"]), 0)
        self.assertEqual(summary["top_products_per_category"][0]["category_rank"], 1)

    def test_unknown_customer_raises(self) -> None:
        with self.assertRaises(EntityNotFoundError):
            self.orders.place_order("missing@example.com", [OrderItemRequest("EL-101", 1)])

    def test_export_category_report_csv(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            out_file = Path(tmpdir) / "report.csv"
            saved = self.analytics.export_category_report_csv(str(out_file))
            self.assertTrue(saved.exists())
            content = saved.read_text(encoding="utf-8")
            self.assertIn("category,product_count,units_sold,total_revenue", content)
            self.assertIn("Electronics", content)


if __name__ == "__main__":
    unittest.main()
