from alembic import context

from critical_app.database import database_engine, database_url


if context.is_offline_mode():
    context.configure(url=database_url(), literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with database_engine().begin() as connection:
        # A concurrent app launch must wait for an in-progress migration.
        connection.exec_driver_sql("SELECT pg_advisory_xact_lock(712054301)")
        context.configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()
