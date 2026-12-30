# StockFlow SQL

**Inventory, Order & Sales Analytics System** built with **Python (OOP)** and **SQL (SQLite)** using zero third-party dependencies.

Designed to demonstrate clean layered architecture, normalized relational database design (3NF), parameterized SQL queries (`INNER`/`LEFT JOIN`, `GROUP BY`, `HAVING`, CTEs, `RANK()`), atomic transactions, core DSA (`heapq` and hash maps), and automated testing.

## Architecture

```text
stockflow-sql/
├── sql/
│   ├── schema.sql          # 6-table 3NF schema, constraints, and indexes
│   └── queries.sql         # Reference SQL analytics queries
├── stockflow/
│   ├── models.py           # Dataclass domain models with OOP properties
│   ├── exceptions.py       # Domain-specific exception hierarchy
│   ├── database.py         # Connection manager, FK enforcement, transactions
│   ├── repositories.py     # Repository pattern with parameterized SQL
│   ├── services.py         # Business logic, heapq alerts, CSV export
│   └── seed.py             # Idempotent sample dataset loader
├── tests/
│   └── test_stockflow.py   # 10 unit & integration tests (in-memory SQLite)
├── main.py                 # Argparse CLI entry point
└── README.md
```

## Database Schema (6 Tables, 3NF)

- `categories` — Product categories (`UNIQUE` name)
- `suppliers` — Supplier contact directory (`UNIQUE` name & email)
- `products` — Catalog items linked to `categories` and `suppliers` with `CHECK` constraints on price/stock
- `customers` — Registered customers (`UNIQUE` email)
- `orders` — Customer orders with status constraint (`PENDING`, `CONFIRMED`, `SHIPPED`, `CANCELLED`)
- `order_items` — Line items linking `orders` and `products` (`ON DELETE CASCADE` on order)

## Key Features

- **Atomic Transactions:** Order placement validates all SKUs and stock before inserting order rows and deducting inventory; any failure rolls back cleanly.
- **Order Cancellation & Stock Restoration:** Cancelling a confirmed order atomically updates its status and restores inventory quantities.
- **DSA Integration:**
  - `heapq` priority queue ranks low-stock products by reorder shortfall urgency.
  - Hash map (`dict`) aggregates duplicate SKUs in `O(n)` before order validation.
- **SQL Analytics & CSV Export:** Revenue by category, top customers (`HAVING`), and best-selling products ranked within each category using a CTE + `RANK() OVER (PARTITION BY ...)`.

## Quick Start

```bash
cd stockflow-sql
python main.py seed
python main.py list-products
python main.py low-stock
python main.py analytics
python main.py place-order --customer aarav.mehta@example.com --items EL-101:2 OF-401:1
python main.py export-report --out reports/category_revenue.csv
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```
