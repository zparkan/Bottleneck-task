import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# مقادیر فایل .env را به متغیرهای محیطی اضافه می‌کند
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is not set. Copy .env.example to .env and fill it in."
    )

# engine = اتصال اصلی به دیتابیس با Connection Pool بهینه شده
# پیش‌فرض SQLAlchemy فقط pool_size=5 و max_overflow=10 است (حداکثر 15 اتصال همزمان).
engine = create_engine(
    DATABASE_URL,
    pool_size=int(os.getenv("DB_POOL_SIZE", "20")),
    max_overflow=int(os.getenv("DB_MAX_OVERFLOW", "30")),
    pool_timeout=int(os.getenv("DB_POOL_TIMEOUT", "30")),
    pool_recycle=1800,
    pool_pre_ping=True,
)

# SessionLocal = کارخانه‌ای که برای هر درخواست یک session (گفتگو با دیتابیس) می‌سازد
SessionLocal = sessionmaker(bind=engine, autoflush=False)


class Base(DeclarativeBase):
    """کلاس پایه‌ی همه‌ی مدل‌های (جدول‌های) دیتابیس."""


def get_db():
    """
    Dependency: برای هر درخواست یک session باز می‌کند
    و بعد از پایان درخواست (حتی اگر خطا بدهد) آن را می‌بندد.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
