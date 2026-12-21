from pydantic import BaseModel


class TopProductItem(BaseModel):
    product_id: int
    name: str
    store_id: int
    store_name: str
    city: str
    units_sold: int
    total_revenue: int


class StoreTopProductItem(BaseModel):
    product_id: int
    name: str
    units_sold: int
    total_revenue: int


class StoreStatsResponse(BaseModel):
    store_id: int
    store_name: str
    city: str
    total_products: int
    total_orders: int
    total_units_sold: int
    total_revenue: int
    avg_order_value: float
    avg_item_price: float
    top_products: list[StoreTopProductItem]


class CitySalesItem(BaseModel):
    city: str
    stores_count: int
    total_orders: int
    total_units_sold: int
    total_revenue: int


class PlatformAnalyticsResponse(BaseModel):
    total_stores: int
    total_products: int
    total_orders: int
    total_units_sold: int
    total_gmv: int
    avg_cart_value: float
    sales_by_city: list[CitySalesItem]


class TopProductsResponse(BaseModel):
    limit: int
    items: list[TopProductItem]
