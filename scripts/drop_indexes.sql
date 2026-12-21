-- Drops secondary indexes created by add_indexes.sql (keeps PKs & unique constraints).
DROP INDEX IF EXISTS idx_stores_owner_id;
DROP INDEX IF EXISTS idx_products_store_id;
DROP INDEX IF EXISTS idx_orders_buyer_id;
DROP INDEX IF EXISTS idx_order_items_order_id;
DROP INDEX IF EXISTS idx_order_items_product_id;
DROP INDEX IF EXISTS idx_cart_items_cart_id;
DROP INDEX IF EXISTS idx_cart_items_product_id;
DROP INDEX IF EXISTS idx_stores_city;
DROP INDEX IF EXISTS idx_products_rating;
DROP INDEX IF EXISTS idx_products_created_at_id;
DROP INDEX IF EXISTS idx_products_price_id;
DROP INDEX IF EXISTS idx_products_sales_count_id;
DROP INDEX IF EXISTS idx_products_store_created_id;
DROP INDEX IF EXISTS idx_products_rating_price;
DROP INDEX IF EXISTS idx_orders_buyer_created_id;
DROP INDEX IF EXISTS idx_order_items_order_product;
DROP INDEX IF EXISTS idx_products_name_trgm;
