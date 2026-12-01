"""Injeção intencional de registros inválidos.

Cerca de 8% das linhas inseridas em cada tabela recebem exatamente um problema
conhecido. Cada tipo de problema corresponde a uma regra de validação da Silver:

- cpf_invalido: dígitos verificadores do CPF não conferem.
- cliente_duplicado: cliente com o mesmo CPF de outro cliente de id menor.
- data_impossivel: nascimento ou pedido no futuro; previsão de entrega
  anterior à criação da entrega.
- valor_negativo: preço, preço unitário ou valor de pagamento negativo.
- referencia_orfa: chave que aponta para um registro inexistente.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

INVALID_RATE = 0.08

# Ids de referências órfãs ficam bem acima de qualquer id real.
ORPHAN_ID_BASE = 900_000_000

PROBLEM_KINDS = (
    "cpf_invalido",
    "cliente_duplicado",
    "data_impossivel",
    "valor_negativo",
    "referencia_orfa",
)

PROBLEMS_BY_TABLE: dict[str, tuple[str, ...]] = {
    "clientes": ("cpf_invalido", "cliente_duplicado", "data_impossivel"),
    "enderecos": ("referencia_orfa",),
    "produtos": ("valor_negativo", "referencia_orfa"),
    "pedidos": ("referencia_orfa", "data_impossivel"),
    "itens_pedido": ("valor_negativo", "referencia_orfa"),
    "pagamentos": ("valor_negativo", "referencia_orfa"),
    "entregas": ("referencia_orfa", "data_impossivel"),
}

ORPHAN_COLUMNS = {
    "produtos": "categoria_id",
    "enderecos": "cliente_id",
    "pedidos": "cliente_id",
    "itens_pedido": "produto_id",
    "pagamentos": "pedido_id",
    "entregas": "pedido_id",
}

MONEY_COLUMNS = {"produtos": "preco", "itens_pedido": "preco_unitario", "pagamentos": "valor"}

DUPLICATED_CUSTOMER_COLUMNS = ("nome", "cpf", "email", "telefone", "data_nascimento")


@dataclass(frozen=True)
class Problem:
    table: str
    id: int
    kind: str


@dataclass
class _Context:
    rows: dict[str, list[dict]]
    rng: random.Random
    now: datetime
    dirty: set[tuple[str, int]] = field(default_factory=set)
    protected: set[tuple[str, int]] = field(default_factory=set)


def cpf_digits(cpf: str | None) -> str:
    return "".join(ch for ch in (cpf or "") if ch.isdigit())


def cpf_is_valid(cpf: str | None) -> bool:
    digits = cpf_digits(cpf)
    if len(digits) != 11 or len(set(digits)) == 1:
        return False
    for size in (9, 10):
        total = sum(int(digits[i]) * (size + 1 - i) for i in range(size))
        if (total * 10) % 11 % 10 != int(digits[size]):
            return False
    return True


def _invalid_cpf(table: str, row: dict, ctx: _Context) -> bool:
    digits = cpf_digits(row["cpf"])
    if len(digits) != 11:
        return False
    row["cpf"] = digits[:10] + str((int(digits[10]) + 1) % 10)
    return True


def _duplicated_customer(table: str, row: dict, ctx: _Context) -> bool:
    sources = [
        c for c in ctx.rows["clientes"]
        if c["id"] < row["id"] and ("clientes", c["id"]) not in ctx.dirty
    ]
    if not sources:
        return False
    source = ctx.rng.choice(sources)
    # A origem precisa continuar válida: ela é o registro que a Silver mantém.
    ctx.protected.add(("clientes", source["id"]))
    for column in DUPLICATED_CUSTOMER_COLUMNS:
        row[column] = source[column]
    return True


def _impossible_date(table: str, row: dict, ctx: _Context) -> bool:
    if table == "clientes":
        row["data_nascimento"] = ctx.now.date() + timedelta(days=ctx.rng.randint(30, 3650))
    elif table == "pedidos":
        row["data_pedido"] = ctx.now + timedelta(days=ctx.rng.randint(30, 1095))
    elif table == "entregas":
        row["data_prevista"] = row["created_at"].date() - timedelta(days=ctx.rng.randint(1, 30))
    else:
        return False
    return True


def _negative_value(table: str, row: dict, ctx: _Context) -> bool:
    column = MONEY_COLUMNS.get(table)
    if column is None or row[column] is None:
        return False
    row[column] = -(abs(row[column]) or Decimal("10.00"))
    return True


def _orphan_reference(table: str, row: dict, ctx: _Context) -> bool:
    column = ORPHAN_COLUMNS.get(table)
    if column is None:
        return False
    row[column] = ORPHAN_ID_BASE + ctx.rng.randint(1, 99_999_999)
    return True


_APPLY = {
    "cpf_invalido": _invalid_cpf,
    "cliente_duplicado": _duplicated_customer,
    "data_impossivel": _impossible_date,
    "valor_negativo": _negative_value,
    "referencia_orfa": _orphan_reference,
}


def apply_dirt(rows: dict[str, list[dict]], rng: random.Random, now: datetime) -> list[Problem]:
    """Altera ~8% das linhas de cada tabela, no lugar, e devolve os problemas aplicados."""
    ctx = _Context(rows=rows, rng=rng, now=now)
    problems: list[Problem] = []
    for table, kinds in PROBLEMS_BY_TABLE.items():
        table_rows = rows.get(table, [])
        target = round(len(table_rows) * INVALID_RATE)
        applied = 0
        for row in rng.sample(table_rows, len(table_rows)):
            if applied >= target:
                break
            if (table, row["id"]) in ctx.protected:
                continue
            for kind in rng.sample(kinds, len(kinds)):
                if _APPLY[kind](table, row, ctx):
                    ctx.dirty.add((table, row["id"]))
                    problems.append(Problem(table, row["id"], kind))
                    applied += 1
                    break
    return problems
