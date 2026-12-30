-- StockFlow SQL: Analytics & Reporting Queries Reference
-- Showcases SELECT, INNER/LEFT JOIN, GROUP BY, HAVING, Subqueries, CTEs, and Window Functions.

-- 1. Product catalog with category and supplier details (Multi-table INNER JOIN)
SELECT
    p.sku,
    p.name          AS product_name,
    c.name          AS category,
    s.name          AS supplier,
    p.unit_price,
    p.stock_qty,
    p.reorder_level
FROM products p
INNER JOIN categories c ON p.category_id = c.id
INNER JOIN suppliers  s ON p.supplier_id = s.id
ORDER BY c.name, p.name;

-- 2. Low-stock products needing reorder (WHERE + arithmetic filter + JOIN)
SELECT
    p.sku,
    p.name,
    c.name                              AS category,
    p.stock_qty,
    p.reorder_level,
    (p.reorder_level - p.stock_qty)     AS shortfall,
    s.email                             AS supplier_email
FROM products p
INNER JOIN categories c ON p.category_id = c.id
INNER JOIN suppliers  s ON p.supplier_id = s.id
WHERE p.stock_qty <= p.reorder_level
ORDER BY shortfall DESC, p.stock_qty ASC;

-- 3. Revenue and units sold by category (LEFT JOIN + GROUP BY + SUM/COUNT)
SELECT
    c.name                                   AS category,
    COUNT(DISTINCT p.id)                     AS product_count,
    COALESCE(SUM(oi.quantity), 0)            AS units_sold,
    ROUND(COALESCE(SUM(oi.line_total), 0), 2) AS total_revenue
FROM categories c
LEFT JOIN products    p  ON p.category_id = c.id
LEFT JOIN order_items oi ON oi.product_id = p.id
LEFT JOIN orders      o  ON o.id = oi.order_id AND o.status != 'CANCELLED'
GROUP BY c.id, c.name
ORDER BY total_revenue DESC;

-- 4. Top customers by spend (JOIN + GROUP BY + HAVING)
SELECT
    cu.full_name,
    cu.email,
    cu.city,
    COUNT(DISTINCT o.id)            AS total_orders,
    ROUND(SUM(o.total_amount), 2)   AS lifetime_spend
FROM customers cu
INNER JOIN orders o ON o.customer_id = cu.id
WHERE o.status != 'CANCELLED'
GROUP BY cu.id, cu.full_name, cu.email, cu.city
HAVING SUM(o.total_amount) > 0
ORDER BY lifetime_spend DESC
LIMIT 5;

-- 5. Best-selling products ranked within each category (CTE + Window Function)
WITH product_sales AS (
    SELECT
        c.name                          AS category,
        p.sku,
        p.name                          AS product_name,
        COALESCE(SUM(oi.quantity), 0)   AS units_sold,
        ROUND(COALESCE(SUM(oi.line_total), 0), 2) AS revenue
    FROM products p
    INNER JOIN categories c ON c.id = p.category_id
    LEFT JOIN order_items oi ON oi.product_id = p.id
    LEFT JOIN orders o ON o.id = oi.order_id AND o.status != 'CANCELLED'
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
ORDER BY category, category_rank;

-- 6. Daily revenue trend (Date grouping)
SELECT
    DATE(o.created_at)              AS order_date,
    COUNT(o.id)                     AS order_count,
    ROUND(SUM(o.total_amount), 2)   AS daily_revenue
FROM orders o
WHERE o.status != 'CANCELLED'
GROUP BY DATE(o.created_at)
ORDER BY order_date DESC;
