from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import database_url
from app.persistence.models import Base
from app.persistence.schema_v1 import TABLES


def include_object(obj, name, kind, reflected, compare_to):
    # PostGIS and the checkpoint library own other tables.
    return kind != "table" or (name not in (*TABLES,"team_location_times") and name in Base.metadata.tables)


options = dict(target_metadata=Base.metadata, include_object=include_object)
if context.is_offline_mode():
    context.configure(url=database_url(), literal_binds=True, **options)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, **options)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
