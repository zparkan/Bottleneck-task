-- Database indexes to fix full table scans, unindexed FK joins, sorting, and substring search.
-- Run AFTER benchmarking without indexes to measure the real before/after improvement.

CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- 1. Single-column B-tree indexes on Foreign Keys (PostgreSQL does NOT index FKs automatically!)
CREATE INDEX IF NOT EXISTS idx_stores_owner_id ON stores (owner_id);
CREATE INDEX IF NOT EXISTS idx_products_store_id ON products (store_id);
CREATE INDEX IF NOT EXISTS idx_orders_buyer_id ON orders (buyer_id);
CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON order_items (order_id);
CREATE INDEX IF NOT EXISTS idx_order_items_product_id ON order_items (product_id);
CREATE INDEX IF NOT EXISTS idx_cart_items_cart_id ON cart_items (cart_id);
CREATE INDEX IF NOT EXISTS idx_cart_items_product_id ON cart_items (product_id);

-- 2. Single-column B-tree indexes for filter & sort columns
CREATE INDEX IF NOT EXISTS idx_stores_city ON stores (city);
CREATE INDEX IF NOT EXISTS idx_products_rating ON products (rating);

-- 3. Composite B-tree indexes matching actual ORDER BY + WHERE patterns
CREATE INDEX IF NOT EXISTS idx_products_created_at_id ON products (created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_products_price_id ON products (price ASC, id ASC);
CREATE INDEX IF NOT EXISTS idx_products_sales_count_id ON products (sales_count DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_products_store_created_id ON products (store_id, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_products_rating_price ON products (rating DESC, price ASC);
CREATE INDEX IF NOT EXISTS idx_orders_buyer_created_id ON orders (buyer_id, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_order_items_order_product ON order_items (order_id, product_id);

-- 4. GIN Trigram index for fast ILIKE '%...%' substring search on Persian & English product names
CREATE INDEX IF NOT EXISTS idx_products_name_trgm ON products USING gin (name gin_trgm_ops);

ANALYZE users, carts, stores, products, orders, order_items;
