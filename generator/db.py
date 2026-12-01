"""Leitura e escrita no Postgres do Supabase.

Só INSERT e UPDATE: exclusões são registradas em ``deleted_at`` e
cancelamentos pelo status, para que a ingestão incremental enxergue tudo.
"""

from __future__ import annotations

from itertools import groupby

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from generator.generation import TABLES, Batch


def connect(url: str) -> psycopg.Connection:
    # autocommit: cada leitura é independente e a escrita abre sua própria transação.
    return psycopg.connect(url, autocommit=True, row_factory=dict_row)


def _table(name: str) -> sql.Identifier:
    return sql.Identifier("public", name)


def count_rows(conn: psycopg.Connection) -> dict[str, int]:
    counts = {}
    for table in TABLES:
        row = conn.execute(sql.SQL("select count(*) as n from {}").format(_table(table))).fetchone()
        counts[table] = row["n"]
    return counts


def load_tables(conn: psycopg.Connection) -> dict[str, list[dict]]:
    return {
        table: conn.execute(sql.SQL("select * from {} order by id").format(_table(table))).fetchall()
        for table in TABLES
    }


def write_batch(conn: psycopg.Connection, batch: Batch) -> None:
    """Grava inserts e updates numa única transação."""
    with conn.transaction(), conn.cursor() as cur:
        for table in TABLES:
            rows = batch.inserts.get(table) or []
            if not rows:
                continue
            columns = list(rows[0])
            query = sql.SQL("insert into {} ({}) values ({})").format(
                _table(table),
                sql.SQL(", ").join(map(sql.Identifier, columns)),
                sql.SQL(", ").join(sql.Placeholder() * len(columns)),
            )
            cur.executemany(query, [tuple(row[c] for c in columns) for row in rows])

        for table in TABLES:
            rows = batch.updates.get(table) or []

            def changed_columns(row: dict) -> tuple[str, ...]:
                return tuple(c for c in row if c != "id")

            for columns, group in groupby(sorted(rows, key=changed_columns), key=changed_columns):
                query = sql.SQL("update {} set {} where id = %s").format(
                    _table(table),
                    sql.SQL(", ").join(
                        sql.SQL("{} = %s").format(sql.Identifier(c)) for c in columns
                    ),
                )
                cur.executemany(query, [(*(row[c] for c in columns), row["id"]) for row in group])
