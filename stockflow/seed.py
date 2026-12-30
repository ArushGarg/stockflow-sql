"""Idempotent seed script populating StockFlow SQL with realistic sample data."""

from stockflow.database import Database
from stockflow.models import OrderItemRequest
from stockflow.repositories import (
    CategoryRepository,
    CustomerRepository,
    ProductRepository,
    SupplierRepository,
)
from stockflow.services import OrderService


def seed_database(db: Database) -> None:
    db.initialize()

    with db.connect() as conn:
        cat_repo = CategoryRepository(conn)
        if cat_repo.list_all():
            return  # Already seeded; keep operation idempotent

        categories = {
            name: cat_repo.create(name, desc).id
            for name, desc in [
                ("Electronics", "Keyboards, mice, monitors, and accessories"),
                ("Storage", "SSDs, HDDs, and USB drives"),
                ("Networking", "Routers, switches, and cables"),
                ("Office", "Ergonomic stands, hubs, and lamps"),
            ]
        }

        sup_repo = SupplierRepository(conn)
        suppliers = {
            name: sup_repo.create(name, email, phone, city).id
            for name, email, phone, city in [
                ("TechSource India", "orders@techsource.in", "080-40001100", "Bangalore"),
                ("Nova Peripherals", "supply@novaperiph.in", "011-41002200", "Noida"),
                ("NetCore Systems", "sales@netcore.in", "022-42003300", "Mumbai"),
            ]
        }

        prod_repo = ProductRepository(conn)
        sample_products = [
            ("EL-101", "Mechanical Keyboard", "Electronics", "Nova Peripherals", 3499.00, 25, 10),
            ("EL-102", "Wireless Ergonomic Mouse", "Electronics", "Nova Peripherals", 1499.00, 6, 12),
            ("EL-103", "27-inch IPS Monitor", "Electronics", "TechSource India", 16499.00, 14, 5),
            ("ST-201", "1TB NVMe SSD", "Storage", "TechSource India", 6299.00, 8, 10),
            ("ST-202", "2TB External HDD", "Storage", "TechSource India", 5499.00, 20, 8),
            ("NW-301", "Wi-Fi 6 Dual-Band Router", "Networking", "NetCore Systems", 4299.00, 15, 6),
            ("NW-302", "8-Port Gigabit Switch", "Networking", "NetCore Systems", 2199.00, 4, 8),
            ("OF-401", "Aluminum Laptop Stand", "Office", "Nova Peripherals", 1899.00, 30, 10),
            ("OF-402", "USB-C 7-in-1 Hub", "Office", "TechSource India", 2599.00, 5, 10),
        ]
        for sku, name, cat, sup, price, qty, reorder in sample_products:
            prod_repo.create(
                sku=sku,
                name=name,
                category_id=categories[cat],
                supplier_id=suppliers[sup],
                unit_price=price,
                stock_qty=qty,
                reorder_level=reorder,
            )

        cust_repo = CustomerRepository(conn)
        for full_name, email, city in [
            ("Aarav Mehta", "aarav.mehta@example.com", "Bangalore"),
            ("Priya Sharma", "priya.sharma@example.com", "Pune"),
            ("Rohan Verma", "rohan.verma@example.com", "Hyderabad"),
            ("Sneha Nair", "sneha.nair@example.com", "Chennai"),
        ]:
            cust_repo.create(full_name, email, city)

    order_service = OrderService(db)
    order_service.place_order(
        "aarav.mehta@example.com",
        [OrderItemRequest("EL-101", 2), OrderItemRequest("OF-401", 2)],
    )
    order_service.place_order(
        "priya.sharma@example.com",
        [OrderItemRequest("EL-103", 1), OrderItemRequest("ST-201", 2)],
    )
    order_service.place_order(
        "rohan.verma@example.com",
        [OrderItemRequest("NW-301", 2), OrderItemRequest("EL-102", 2)],
    )
    order_service.place_order(
        "sneha.nair@example.com",
        [OrderItemRequest("ST-202", 3), OrderItemRequest("OF-402", 2)],
    )
