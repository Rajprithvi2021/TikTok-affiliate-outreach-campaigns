from __future__ import annotations

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

# Define a metadata object without a default schema for SQLite compatibility
# During production (PostgreSQL), the schema is defined at the model level
metadata = MetaData()

class Base(DeclarativeBase):
    metadata = metadata
