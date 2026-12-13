import os

from dotenv import load_dotenv
from sqlalchemy import create_engine

from alembic import context
from app.db.base import Base
from app.db.models import (  # noqa: F401
    assets,
    audit,
    directory,
    events,
    identity,
    inventories,
    qualifications,
    readiness,
)

load_dotenv()
url = os.environ["MIGRATION_DATABASE_URL"]
if not url.startswith("postgresql+psycopg://"):
    raise RuntimeError("PostgreSQL migration URL required")

if context.is_offline_mode():
    context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url, hide_parameters=True)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
