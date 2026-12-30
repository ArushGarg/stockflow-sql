"""Object-oriented domain models for StockFlow SQL."""

from dataclasses import dataclass, field
from typing import List


@dataclass(frozen=True)
class Category:
    id: int
    name: str
    description: str = ""


@dataclass(frozen=True)
class Supplier:
    id: int
    name: str
    email: str
    phone: str = ""
    city: str = ""


@dataclass(frozen=True)
class Product:
    id: int
    sku: str
    name: str
    category_id: int
    supplier_id: int
    unit_price: float
    stock_qty: int
    reorder_level: int = 10
    category_name: str = ""
    supplier_name: str = ""

    @property
    def needs_reorder(self) -> bool:
        """Return True when current stock is at or below reorder threshold."""
        return self.stock_qty <= self.reorder_level

    @property
    def shortfall(self) -> int:
        """Units required to return stock above the reorder level."""
        return max(0, self.reorder_level - self.stock_qty)


@dataclass(frozen=True)
class Customer:
    id: int
    full_name: str
    email: str
    city: str = ""


@dataclass(frozen=True)
class OrderItemRequest:
    sku: str
    quantity: int


@dataclass(frozen=True)
class OrderItem:
    id: int
    order_id: int
    product_id: int
    sku: str
    product_name: str
    quantity: int
    unit_price: float
    line_total: float


@dataclass
class Order:
    id: int
    customer_id: int
    customer_name: str
    status: str
    total_amount: float
    created_at: str
    items: List[OrderItem] = field(default_factory=list)
