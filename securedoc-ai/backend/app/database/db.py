import os
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

DATABASE_URL = os.getenv('DATABASE_URL', 'sqlite:///./securedoc.db')
is_sqlite = DATABASE_URL.startswith('sqlite')
connect_args = {'check_same_thread': False, 'timeout': 30} if is_sqlite else {}
pool_kwargs = {'pool_size': 20, 'max_overflow': 40} if (is_sqlite and ':memory:' not in DATABASE_URL) else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, **pool_kwargs)

if is_sqlite:
    @event.listens_for(engine, 'connect')
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        """Enable SQLite foreign key constraints and busy_timeout per connection."""
        cursor = dbapi_connection.cursor()
        cursor.execute('PRAGMA foreign_keys=ON')
        cursor.execute('PRAGMA busy_timeout=30000')
        cursor.close()

    if ':memory:' not in DATABASE_URL:
        try:
            with engine.connect() as _conn:
                _conn.exec_driver_sql('PRAGMA journal_mode=WAL')
                _conn.exec_driver_sql('PRAGMA synchronous=NORMAL')
        except Exception:
            pass

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db():
    """Yield a scoped SQLAlchemy database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
