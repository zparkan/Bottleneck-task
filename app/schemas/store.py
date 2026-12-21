from pydantic import BaseModel, ConfigDict, Field


class StoreCreate(BaseModel):
    # فاصله‌های اول و آخر حذف می‌شن تا اسمِ "   " (فقط فاصله) قبول نشه
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(..., min_length=1, max_length=100)
    city: str = Field("تهران", min_length=1, max_length=50)
    description: str | None = None


class StoreResponse(BaseModel):
    id: int
    name: str
    city: str
    description: str | None

    model_config = ConfigDict(from_attributes=True)


class StoreBrief(BaseModel):
    """خلاصه‌ی غرفه: برای نمایش داخل اطلاعات محصول."""
    id: int
    name: str
    city: str

    model_config = ConfigDict(from_attributes=True)
