"""Repository layer encapsulating parameterized SQL queries."""

from abc import ABC
import sqlite3
from typing import Any, Dict, List, Optional

from stockflow.exceptions import DuplicateEntityError, EntityNotFoundError
from stockflow.models import Category, Customer, Order, OrderItem, Product, Supplier


class BaseRepository(ABC):
    """Base repository holding common database access helper."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn


class CategoryRepository(BaseRepository):
    def create(self, name: str, description: str = "") -> Category:
        try:
            cur = self.conn.execute(
                "INSERT INTO categories (name, description) VALUES (?, ?)",
                (name.strip(), description.strip()),
            )
        except sqlite3.IntegrityError as exc:
            raise DuplicateEntityError(f"Category '{name}' already exists.") from exc
        return Category(id=cur.lastrowid, name=name.strip(), description=description.strip())

    def get_by_name(self, name: str) -> Optional[Category]:
        row = self.conn.execute(
            "SELECT id, name, description FROM categories WHERE LOWER(name) = LOWER(?)",
            (name.strip(),),
        ).fetchone()
        return Category(**dict(row)) if row else None

    def list_all(self) -> List[Category]:
        rows = self.conn.execute(
            "SELECT id, name, description FROM categories ORDER BY name"
        ).fetchall()
        return [Category(**dict(r)) for r in rows]


class SupplierRepository(BaseRepository):
    def create(self, name: str, email: str, phone: str = "", city: str = "") -> Supplier:
        try:
            cur = self.conn.execute(
                "INSERT INTO suppliers (name, email, phone, city) VALUES (?, ?, ?, ?)",
                (name.strip(), email.strip().lower(), phone.strip(), city.strip()),
            )
        except sqlite3.IntegrityError as exc:
            raise DuplicateEntityError(f"Supplier '{name}' or email '{email}' already exists.") from exc
        return Supplier(
            id=cur.lastrowid,
            name=name.strip(),
            email=email.strip().lower(),
            phone=phone.strip(),
            city=city.strip(),
        )

    def get_by_name(self, name: str) -> Optional[Supplier]:
        row = self.conn.execute(
            "SELECT id, name, email, phone, city FROM suppliers WHERE LOWER(name) = LOWER(?)",
            (name.strip(),),
        ).fetchone()
        return Supplier(**dict(row)) if row else None


class CustomerRepository(BaseRepository):
    def create(self, full_name: str, email: str, city: str = "") -> Customer:
        try:
            cur = self.conn.execute(
                "INSERT INTO customers (full_name, email, city) VALUES (?, ?, ?)",
                (full_name.strip(), email.strip().lower(), city.strip()),
            )
        except sqlite3.IntegrityError as exc:
            raise DuplicateEntityError(f"Customer with email '{email}' already exists.") from exc
        return Customer(
            id=cur.lastrowid,
            full_name=full_name.strip(),
            email=email.strip().lower(),
            city=city.strip(),
        )

    def get_by_email(self, email: str) -> Optional[Customer]:
        row = self.conn.execute(
            "SELECT id, full_name, email, city FROM customers WHERE LOWER(email) = LOWER(?)",
            (email.strip(),),
        ).fetchone()
        return Customer(**dict(row)) if row else None

    def list_all(self) -> List[Customer]:
        rows = self.conn.execute(
            "SELECT id, full_name, email, city FROM customers ORDER BY full_name"
        ).fetchall()
        return [Customer(**dict(r)) for r in rows]


class ProductRepository(BaseRepository):
    _BASE_SELECT = """
        SELECT
            p.id,
            p.sku,
            p.name,
            p.category_id,
            p.supplier_id,
            p.unit_price,
            p.stock_qty,
            p.reorder_level,
            c.name AS category_name,
            s.name AS supplier_name
        FROM products p
        INNER JOIN categories c ON p.category_id = c.id
        INNER JOIN suppliers  s ON p.supplier_id = s.id
    """

    def create(
        self,
        sku: str,
        name: str,
        category_id: int,
        supplier_id: int,
        unit_price: float,
        stock_qty: int,
        reorder_level: int = 10,
    ) -> Product:
        try:
            cur = self.conn.execute(
                """
                INSERT INTO products
                    (sku, name, category_id, supplier_id, unit_price, stock_qty, reorder_level)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (sku.strip().upper(), name.strip(), category_id, supplier_id, unit_price, stock_qty, reorder_level),
            )
        except sqlite3.IntegrityError as exc:
            raise DuplicateEntityError(f"Product with SKU '{sku}' already exists.") from exc
        product = self.get_by_id(cur.lastrowid)
        assert product is not None
        return product

    def get_by_id(self, product_id: int) -> Optional[Product]:
        row = self.conn.execute(
            f"{self._BASE_SELECT} WHERE p.id = ?",
            (product_id,),
        ).fetchone()
        return Product(**dict(row)) if row else None

    def get_by_sku(self, sku: str) -> Optional[Product]:
        row = self.conn.execute(
            f"{self._BASE_SELECT} WHERE UPPER(p.sku) = UPPER(?)",
            (sku.strip(),),
        ).fetchone()
        return Product(**dict(row)) if row else None

    def list_all(self, search: Optional[str] = None, category: Optional[str] = None) -> List[Product]:
        clauses: List[str] = []
        params: List[Any] = []
        if search:
            clauses.append("(LOWER(p.name) LIKE ? OR LOWER(p.sku) LIKE ?)")
            pattern = f"%{search.strip().lower()}%"
            params.extend([pattern, pattern])
        if category:
            clauses.append("LOWER(c.name) = LOWER(?)")
            params.append(category.strip())
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"{self._BASE_SELECT} {where_sql} ORDER BY c.name, p.name",
            params,
        ).fetchall()
        return [Product(**dict(r)) for r in rows]

    def list_low_stock(self) -> List[Product]:
        rows = self.conn.execute(
            f"""
            {self._BASE_SELECT}
            WHERE p.stock_qty <= p.reorder_level
            ORDER BY (p.reorder_level - p.stock_qty) DESC, p.stock_qty ASC
            """
        ).fetchall()
        return [Product(**dict(r)) for r in rows]

    def update_stock(self, product_id: int, delta: int) -> None:
        cur = self.conn.execute(
            "UPDATE products SET stock_qty = stock_qty + ? WHERE id = ? AND stock_qty + ? >= 0",
            (delta, product_id, delta),
        )
        if cur.rowcount == 0:
            raise EntityNotFoundError(f"Stock update failed for product id={product_id}.")


class OrderRepository(BaseRepository):
    def create_order(self, customer_id: int, total_amount: float, status: str = "CONFIRMED") -> int:
        cur = self.conn.execute(
            "INSERT INTO orders (customer_id, status, total_amount) VALUES (?, ?, ?)",
            (customer_id, status, round(total_amount, 2)),
        )
        return int(cur.lastrowid)

    def add_item(
        self,
        order_id: int,
        product_id: int,
        quantity: int,
        unit_price: float,
    ) -> None:
        line_total = round(quantity * unit_price, 2)
        self.conn.execute(
            """
            INSERT INTO order_items (order_id, product_id, quantity, unit_price, line_total)
            VALUES (?, ?, ?, ?, ?)
            """,
            (order_id, product_id, quantity, unit_price, line_total),
        )

    def get_by_id(self, order_id: int) -> Optional[Order]:
        row = self.conn.execute(
            """
            SELECT o.id, o.customer_id, cu.full_name AS customer_name,
                   o.status, o.total_amount, o.created_at
            FROM orders o
            INNER JOIN customers cu ON cu.id = o.customer_id
            WHERE o.id = ?
            """,
            (order_id,),
        ).fetchone()
        if not row:
            return None
        item_rows = self.conn.execute(
            """
            SELECT oi.id, oi.order_id, oi.product_id, p.sku, p.name AS product_name,
                   oi.quantity, oi.unit_price, oi.line_total
            FROM order_items oi
            INNER JOIN products p ON p.id = oi.product_id
            WHERE oi.order_id = ?
            ORDER BY oi.id
            """,
            (order_id,),
        ).fetchall()
        return Order(
            **dict(row),
            items=[OrderItem(**dict(item)) for item in item_rows],
        )

    def list_orders(self, limit: int = 20) -> List[Order]:
        rows = self.conn.execute(
            """
            SELECT o.id, o.customer_id, cu.full_name AS customer_name,
                   o.status, o.total_amount, o.created_at
            FROM orders o
            INNER JOIN customers cu ON cu.id = o.customer_id
            ORDER BY o.id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [Order(**dict(r)) for r in rows]

    def update_status(self, order_id: int, status: str) -> None:
        cur = self.conn.execute(
            "UPDATE orders SET status = ? WHERE id = ?",
            (status, order_id),
        )
        if cur.rowcount == 0:
            raise EntityNotFoundError(f"Order id={order_id} not found.")


class AnalyticsRepository(BaseRepository):
    """Read-only reporting queries using JOIN, GROUP BY, HAVING, CTE & RANK()."""

    def revenue_by_category(self) -> List[Dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT
                c.name                                    AS category,
                COUNT(DISTINCT p.id)                      AS product_count,
                COALESCE(SUM(oi.quantity), 0)             AS units_sold,
                ROUND(COALESCE(SUM(oi.line_total), 0), 2) AS total_revenue
            FROM categories c
            LEFT JOIN products    p  ON p.category_id = c.id
            LEFT JOIN order_items oi ON oi.product_id = p.id
            LEFT JOIN orders      o  ON o.id = oi.order_id AND o.status != 'CANCELLED'
            GROUP BY c.id, c.name
            ORDER BY total_revenue DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]

    def top_customers(self, limit: int = 5) -> List[Dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT
                cu.full_name,
                cu.email,
                cu.city,
                COUNT(DISTINCT o.id)          AS total_orders,
                ROUND(SUM(o.total_amount), 2) AS lifetime_spend
            FROM customers cu
            INNER JOIN orders o ON o.customer_id = cu.id
            WHERE o.status != 'CANCELLED'
            GROUP BY cu.id, cu.full_name, cu.email, cu.city
            HAVING SUM(o.total_amount) > 0
            ORDER BY lifetime_spend DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def top_products_per_category(self) -> List[Dict[str, Any]]:
        rows = self.conn.execute(
            """
            WITH product_sales AS (
                SELECT
                    c.name                                    AS category,
                    p.sku,
                    p.name                                    AS product_name,
                    COALESCE(SUM(oi.quantity), 0)             AS units_sold,
                    ROUND(COALESCE(SUM(oi.line_total), 0), 2) AS revenue
                FROM products p
                INNER JOIN categories c   ON c.id = p.category_id
                LEFT  JOIN order_items oi ON oi.product_id = p.id
                LEFT  JOIN orders o       ON o.id = oi.order_id AND o.status != 'CANCELLED'
                GROUP BY p.id, c.name, p.sku, p.name
            )
            SELECT
                category,
                sku,
                product_name,
                units_sold,
                revenue,
                RANK() OVER (PARTITION BY category ORDER BY revenue DESC) AS category_rank
            FROM product_sales
            ORDER BY category, category_rank
            """
        ).fetchall()
        return [dict(r) for r in rows]
