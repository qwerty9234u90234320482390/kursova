"""Підключення до PostgreSQL (одне з'єднання на запит)."""
from flask import current_app, g


def get_conn():
    if "db" not in g:
        # імпорт тут, щоб застосунок і тести запускалися й без встановленого драйвера
        import psycopg
        from psycopg.rows import dict_row

        g.db = psycopg.connect(current_app.config["DATABASE_URL"], row_factory=dict_row)
    return g.db


def close_db(_exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_app(app):
    app.teardown_appcontext(close_db)
