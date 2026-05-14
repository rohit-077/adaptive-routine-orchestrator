from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from api.config import settings

engine = create_engine(settings.database_url, pool_size=settings.database_pool_size)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
