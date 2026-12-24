"""SQLite connection ownership for the isolated SV-05B.2 candidate."""
from contextlib import contextmanager
import sqlite3


@contextmanager
def managed_connection(database, *, row_factory=None):
    """Close connections opened here. Borrowed connections remain caller-owned.

    Owned connections retain sqlite3's transaction context behaviour. Borrowed
    connections are neither committed nor rolled back by this helper.
    """
    borrowed = isinstance(database, sqlite3.Connection)
    connection = database if borrowed else sqlite3.connect(database)
    previous_factory = connection.row_factory
    try:
        if row_factory is not None:
            connection.row_factory = row_factory
        if borrowed:
            yield connection
        else:
            with connection:
                yield connection
    finally:
        if borrowed:
            if row_factory is not None:
                connection.row_factory = previous_factory
        else:
            connection.close()
