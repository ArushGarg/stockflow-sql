"""Service layer implementing business rules, DSA helpers, and transactions."""

import csv
import heapq
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from stockflow.database import Database
from stockflow.exceptions import (
    EntityNotFoundError,
    InsufficientStockError,
    ValidationError,
)
from stockflow.models import Order, OrderItemRequest, Product
from stockflow.repositories import (
    AnalyticsRepository,
    CategoryRepository,
    CustomerRepository,
    OrderRepository,
    ProductRepository,
    SupplierRepository,
)

logger = logging.getLogger(__name__)


class InventoryService:
    """Manages catalog items, restocking, and priority low-stock alerts."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def add_product(
        self,
        sku: str,
        name: str,
        category_name: str,
        supplier_name: str,
        unit_price: float,
        stock_qty: int,
        reorder_level: int = 10,
    ) -> Product:
        if not sku.strip() or not name.strip():
            raise ValidationError("SKU and product name are required.")
        if unit_price < 0:
            raise ValidationError("Unit price cannot be negative.")
        if stock_qty < 0 or reorder_level < 0:
            raise ValidationError("Stock quantity and reorder level must be non-negative.")

        with self.db.connect() as conn:
            category = CategoryRepository(conn).get_by_name(category_name)
            if category is None:
                raise EntityNotFoundError(f"Category '{category_name}' not found.")
            supplier = SupplierRepository(conn).get_by_name(supplier_name)
            if supplier is None:
                raise EntityNotFoundError(f"Supplier '{supplier_name}' not found.")
            product = ProductRepository(conn).create(
                sku=sku,
                name=name,
                category_id=category.id,
                supplier_id=supplier.id,
                unit_price=unit_price,
                stock_qty=stock_qty,
                reorder_level=reorder_level,
            )
            logger.info("Created product %s (%s)", product.sku, product.name)
            return product

    def restock_product(self, sku: str, quantity: int) -> Product:
        if quantity <= 0:
            raise ValidationError("Restock quantity must be positive.")
        with self.db.connect() as conn:
            repo = ProductRepository(conn)
            product = repo.get_by_sku(sku)
            if product is None:
                raise EntityNotFoundError(f"Product SKU '{sku}' not found.")
            repo.update_stock(product.id, quantity)
            updated = repo.get_by_id(product.id)
            assert updated is not None
            logger.info("Restocked %s by +%d (new qty=%d)", sku, quantity, updated.stock_qty)
            return updated

    def list_products(self, search: Optional[str] = None, category: Optional[str] = None) -> List[Product]:
        with self.db.connect() as conn:
            return ProductRepository(conn).list_all(search=search, category=category)

    def get_priority_reorder_queue(self) -> List[Product]:
        """Use a min-heap (heapq) to rank low-stock products by urgency."""
        with self.db.connect() as conn:
            low_stock = ProductRepository(conn).list_low_stock()

        heap: List[Tuple[int, int, str, Product]] = []
        for prod in low_stock:
            # Highest shortfall first, then lowest stock_qty, then SKU for deterministic order
            heapq.heappush(heap, (-prod.shortfall, prod.stock_qty, prod.sku, prod))
        return [heapq.heappop(heap)[3] for _ in range(len(heap))]


class OrderService:
    """Handles transactional order creation and cancellation."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def place_order(self, customer_email: str, item_requests: List[OrderItemRequest]) -> Order:
        if not item_requests:
            raise ValidationError("An order must contain at least one item.")

        # Aggregate duplicate SKUs in a single pass using a hash map (dict)
        qty_by_sku: Dict[str, int] = {}
        for req in item_requests:
            sku = req.sku.strip().upper()
            if not sku or req.quantity <= 0:
                raise ValidationError(f"Invalid order item: sku='{req.sku}', qty={req.quantity}.")
            qty_by_sku[sku] = qty_by_sku.get(sku, 0) + req.quantity

        with self.db.connect() as conn:
            customer = CustomerRepository(conn).get_by_email(customer_email)
            if customer is None:
                raise EntityNotFoundError(f"Customer '{customer_email}' not found.")

            product_repo = ProductRepository(conn)
            order_repo = OrderRepository(conn)

            # Validate all SKUs and stock before mutating any row (atomic transaction)
            resolved_items: List[Tuple[Product, int]] = []
            total_amount = 0.0
            for sku, qty in qty_by_sku.items():
                product = product_repo.get_by_sku(sku)
                if product is None:
                    raise EntityNotFoundError(f"Product SKU '{sku}' not found.")
                if product.stock_qty < qty:
                    raise InsufficientStockError(
                        f"Insufficient stock for {sku}: requested {qty}, available {product.stock_qty}."
                    )
                resolved_items.append((product, qty))
                total_amount += product.unit_price * qty

            order_id = order_repo.create_order(customer.id, total_amount, status="CONFIRMED")
            for product, qty in resolved_items:
                order_repo.add_item(order_id, product.id, qty, product.unit_price)
                product_repo.update_stock(product.id, -qty)

            order = order_repo.get_by_id(order_id)
            assert order is not None
            logger.info("Placed order #%d for %s total=%.2f", order_id, customer.email, total_amount)
            return order

    def cancel_order(self, order_id: int) -> Order:
        """Cancel a confirmed order and restore its stock atomically."""
        with self.db.connect() as conn:
            order_repo = OrderRepository(conn)
            product_repo = ProductRepository(conn)
            order = order_repo.get_by_id(order_id)
            if order is None:
                raise EntityNotFoundError(f"Order #{order_id} not found.")
            if order.status == "CANCELLED":
                raise ValidationError(f"Order #{order_id} is already cancelled.")
            if order.status == "SHIPPED":
                raise ValidationError(f"Shipped order #{order_id} cannot be cancelled.")

            order_repo.update_status(order_id, "CANCELLED")
            for item in order.items:
                product_repo.update_stock(item.product_id, item.quantity)

            updated = order_repo.get_by_id(order_id)
            assert updated is not None
            logger.info("Cancelled order #%d and restored stock", order_id)
            return updated

    def list_orders(self, limit: int = 20) -> List[Order]:
        with self.db.connect() as conn:
            return OrderRepository(conn).list_orders(limit=limit)


class AnalyticsService:
    """Provides SQL analytics summaries and CSV report export."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def summary(self) -> Dict[str, List[Dict[str, Any]]]:
        with self.db.connect() as conn:
            repo = AnalyticsRepository(conn)
            return {
                "revenue_by_category": repo.revenue_by_category(),
                "top_customers": repo.top_customers(limit=5),
                "top_products_per_category": repo.top_products_per_category(),
            }

    def export_category_report_csv(self, output_path: str) -> Path:
        rows = self.summary()["revenue_by_category"]
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=["category", "product_count", "units_sold", "total_revenue"],
            )
            writer.writeheader()
            writer.writerows(rows)
        logger.info("Exported category report to %s", path)
        return path
