"""Linha de comando do gerador.

Uso:
    uv run python -m generator seed [--seed N] [--dry-run]
    uv run python -m generator incremental [--seed N] [--dry-run]

A conexão vem de ``SUPABASE_DB_URL``, lida do ``.env``.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
from datetime import datetime

from dotenv import load_dotenv

from generator import db
from generator.generation import (
    BRT,
    TABLES,
    Batch,
    build_state,
    generate_incremental,
    generate_seed,
)


def _print_summary(mode: str, seed: int, batch: Batch) -> None:
    print(f"Modo {mode}, semente {seed}")
    print(f"{'tabela':<14}{'inseridas':>11}{'atualizadas':>13}{'inválidas':>11}")
    for table in TABLES:
        inserted = len(batch.inserts.get(table, []))
        updated = len(batch.updates.get(table, []))
        invalid = len(batch.invalid_ids(table))
        print(f"{table:<14}{inserted:>11}{updated:>13}{invalid:>11}")
    total = sum(len(rows) for rows in batch.inserts.values())
    rate = len(batch.problems) / total if total else 0
    print(f"Inválidos: {len(batch.problems)} de {total} linhas inseridas ({rate:.1%}).")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="generator", description="Gerador de dados fictícios da Galahu Store."
    )
    parser.add_argument("mode", choices=("seed", "incremental"), help="seed: carga inicial; incremental: nova carga")
    parser.add_argument(
        "--seed",
        type=int,
        help="semente aleatória, para reproduzir uma execução; não repita a mesma semente "
        "em incrementais consecutivos, porque CPFs e e-mails se repetiriam",
    )
    parser.add_argument("--dry-run", action="store_true", help="gera e mostra o resumo, sem gravar")
    args = parser.parse_args(argv)

    load_dotenv()
    url = os.environ.get("SUPABASE_DB_URL")
    if not url:
        print("SUPABASE_DB_URL não definida. Copie .env.example para .env e preencha.", file=sys.stderr)
        return 1

    seed = args.seed if args.seed is not None else random.randrange(2**31)
    now = datetime.now(BRT)

    with db.connect(url) as conn:
        if args.mode == "seed":
            counts = db.count_rows(conn)
            if any(counts.values()):
                print("O banco já tem dados; o seed só roda com as tabelas vazias.", file=sys.stderr)
                return 1
            batch = generate_seed(now=now, seed=seed)
        else:
            tables = db.load_tables(conn)
            if not tables["pedidos"]:
                print("Nenhum pedido no banco. Rode o seed primeiro.", file=sys.stderr)
                return 1
            batch = generate_incremental(build_state(tables), now=now, seed=seed)

        _print_summary(args.mode, seed, batch)
        if args.dry_run:
            print("--dry-run: nada foi gravado.")
            return 0

        db.write_batch(conn, batch)
        print("Gravado no Supabase. Linhas por tabela agora:")
        for table, count in db.count_rows(conn).items():
            print(f"  {table:<14}{count:>8}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
