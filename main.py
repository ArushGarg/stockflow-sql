"""Command-line interface for StockFlow SQL."""

import argparse
import logging
from typing import List, Sequence

from stockflow.database import Database
from stockflow.exceptions import StockFlowError
from stockflow.models import OrderItemRequest
from stockflow.seed import seed_database
from stockflow.services import AnalyticsService, InventoryService, OrderService


def _print_table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> None:
    if not rows:
        print("(no records)")
        return
    widths = [len(h) for h in headers]
    str_rows = [[str(cell) for cell in row] for row in rows]
    for row in str_rows:
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], len(cell))
    fmt = " | ".join(f"{{:<{w}}}" for w in widths)
    print(fmt.format(*headers))
    print("-+-".join("-" * w for w in widths))
    for row in str_rows:
        print(fmt.format(*row))


def _parse_item_tokens(tokens: List[str]) -> List[OrderItemRequest]:
    items: List[OrderItemRequest] = []
    for token in tokens:
        if ":" not in token:
            raise ValueError(f"Invalid item format '{token}'. Expected SKU:QTY (e.g. EL-101:2).")
        sku, raw_qty = token.split(":", 1)
        items.append(OrderItemRequest(sku=sku, quantity=int(raw_qty)))
    return items


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="stockflow",
        description="StockFlow SQL - Inventory, Order & Sales Analytics CLI",
    )
    parser.add_argument("--db", default="stockflow.db", help="Path to SQLite database file.")
    parser.add_argument("--verbose", action="store_true", help="Enable INFO logging.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Initialize the SQLite schema.")
    sub.add_parser("seed", help="Initialize and seed sample inventory/orders.")

    p_list = sub.add_parser("list-products", help="List products with optional filters.")
    p_list.add_argument("--search", default=None, help="Filter by SKU or product name.")
    p_list.add_argument("--category", default=None, help="Filter by category name.")

    sub.add_parser("low-stock", help="Show prioritized low-stock reorder queue.")

    p_restock = sub.add_parser("restock", help="Increase stock quantity for a SKU.")
    p_restock.add_argument("sku", help="Product SKU (e.g. EL-102).")
    p_restock.add_argument("qty", type=int, help="Units to add.")

    p_order = sub.add_parser("place-order", help="Place a transactional order.")
    p_order.add_argument("--customer", required=True, help="Customer email.")
    p_order.add_argument("--items", nargs="+", required=True, help="Items as SKU:QTY pairs.")

    p_cancel = sub.add_parser("cancel-order", help="Cancel an order and restore inventory.")
    p_cancel.add_argument("order_id", type=int, help="Order ID to cancel.")

    sub.add_parser("list-orders", help="List recent orders.")
    sub.add_parser("analytics", help="Run SQL analytics reports.")

    p_export = sub.add_parser("export-report", help="Export category revenue report to CSV.")
    p_export.add_argument("--out", default="reports/category_revenue.csv", help="Output CSV path.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.verbose:
        logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    db = Database(args.db)
    inventory = InventoryService(db)
    orders = OrderService(db)
    analytics = AnalyticsService(db)

    try:
        if args.command == "init":
            db.initialize()
            print(f"Initialized database at {args.db}")
        elif args.command == "seed":
            seed_database(db)
            print(f"Seeded sample data into {args.db}")
        elif args.command == "list-products":
            products = inventory.list_products(search=args.search, category=args.category)
            _print_table(
                ["SKU", "Product", "Category", "Supplier", "Price", "Stock", "Reorder"],
                [
                    (p.sku, p.name, p.category_name, p.supplier_name, f"{p.unit_price:.2f}", p.stock_qty, p.reorder_level)
                    for p in products
                ],
            )
        elif args.command == "low-stock":
            queue = inventory.get_priority_reorder_queue()
            _print_table(
                ["SKU", "Product", "Stock", "Reorder Level", "Shortfall", "Supplier"],
                [(p.sku, p.name, p.stock_qty, p.reorder_level, p.shortfall, p.supplier_name) for p in queue],
            )
        elif args.command == "restock":
            prod = inventory.restock_product(args.sku, args.qty)
            print(f"Restocked {prod.sku}: new stock = {prod.stock_qty}")
        elif args.command == "place-order":
            items = _parse_item_tokens(args.items)
            order = orders.place_order(args.customer, items)
            print(f"Order #{order.id} confirmed for {order.customer_name} | Total: {order.total_amount:.2f}")
            _print_table(
                ["SKU", "Product", "Qty", "Unit Price", "Line Total"],
                [(i.sku, i.product_name, i.quantity, f"{i.unit_price:.2f}", f"{i.line_total:.2f}") for i in order.items],
            )
        elif args.command == "cancel-order":
            order = orders.cancel_order(args.order_id)
            print(f"Order #{order.id} status updated to {order.status}; stock restored.")
        elif args.command == "list-orders":
            rows = orders.list_orders()
            _print_table(
                ["Order ID", "Customer", "Status", "Total", "Created At"],
                [(o.id, o.customer_name, o.status, f"{o.total_amount:.2f}", o.created_at) for o in rows],
            )
        elif args.command == "analytics":
            data = analytics.summary()
            print("\n=== Revenue by Category ===")
            _print_table(
                ["Category", "Products", "Units Sold", "Total Revenue"],
                [(r["category"], r["product_count"], r["units_sold"], f"{r['total_revenue']:.2f}") for r in data["revenue_by_category"]],
            )
            print("\n=== Top Customers by Spend ===")
            _print_table(
                ["Customer", "City", "Orders", "Lifetime Spend"],
                [(r["full_name"], r["city"], r["total_orders"], f"{r['lifetime_spend']:.2f}") for r in data["top_customers"]],
            )
            print("\n=== Top Products Ranked Per Category (CTE + RANK()) ===")
            _print_table(
                ["Category", "Rank", "SKU", "Product", "Units", "Revenue"],
                [
                    (r["category"], r["category_rank"], r["sku"], r["product_name"], r["units_sold"], f"{r['revenue']:.2f}")
                    for r in data["top_products_per_category"]
                ],
            )
        elif args.command == "export-report":
            path = analytics.export_category_report_csv(args.out)
            print(f"Exported category revenue report to {path}")
        return 0
    except (StockFlowError, ValueError) as exc:
        print(f"Error: {exc}")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
