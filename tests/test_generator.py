"""Testes do gerador de dados, sem banco.

Exercitam as funções que geram os registros em memória (seed e incremental)
e conferem volume, taxa de inválidos, colunas de controle, chaves e regras de
avanço de status.
"""

from datetime import datetime, timedelta

import pytest

from generator.dirt import INVALID_RATE, PROBLEM_KINDS, cpf_digits, cpf_is_valid
from generator.generation import (
    BRT,
    TABLES,
    IncrementalConfig,
    SeedConfig,
    build_state,
    generate_incremental,
    generate_seed,
)

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=BRT)
LATER = NOW + timedelta(days=1)

FOREIGN_KEYS = {
    "produtos": {"categoria_id": "categorias"},
    "enderecos": {"cliente_id": "clientes"},
    "pedidos": {"cliente_id": "clientes", "endereco_id": "enderecos"},
    "itens_pedido": {"pedido_id": "pedidos", "produto_id": "produtos"},
    "pagamentos": {"pedido_id": "pedidos"},
    "entregas": {"pedido_id": "pedidos"},
}
MONEY_COLUMNS = {"produtos": "preco", "itens_pedido": "preco_unitario", "pagamentos": "valor"}

ALLOWED_ORDER_STATUS = {
    "aguardando_pagamento": {"pago", "cancelado"},
    "pago": {"enviado", "cancelado"},
    "enviado": {"entregue", "cancelado"},
}
ALLOWED_PAYMENT_STATUS = {
    "pendente": {"aprovado", "recusado"},
    "aprovado": {"estornado"},
}
PAYMENT_STATUS_BY_ORDER = {
    "aguardando_pagamento": {"pendente"},
    "pago": {"aprovado"},
    "enviado": {"aprovado"},
    "entregue": {"aprovado"},
    "cancelado": {"recusado", "estornado"},
}


@pytest.fixture(scope="module")
def seed_batch():
    return generate_seed(SeedConfig(), now=NOW, seed=42)


@pytest.fixture(scope="module")
def seed_rows(seed_batch):
    return seed_batch.inserts


@pytest.fixture(scope="module")
def incremental(seed_rows):
    state = build_state(seed_rows)
    batch = generate_incremental(state, IncrementalConfig(), now=LATER, seed=7)
    return state, batch


def broken_rules(table, row, rows, now):
    """Regras que a Silver vai aplicar; devolve as que o registro viola."""
    broken = set()
    for column, target in FOREIGN_KEYS.get(table, {}).items():
        if row[column] not in {r["id"] for r in rows[target]}:
            broken.add("referencia_orfa")
    column = MONEY_COLUMNS.get(table)
    if column and row[column] < 0:
        broken.add("valor_negativo")
    if table == "clientes":
        if not cpf_is_valid(row["cpf"]):
            broken.add("cpf_invalido")
        if any(
            c["id"] < row["id"] and cpf_digits(c["cpf"]) == cpf_digits(row["cpf"])
            for c in rows["clientes"]
        ):
            broken.add("cliente_duplicado")
        if row["data_nascimento"] > now.date():
            broken.add("data_impossivel")
    if table == "pedidos" and row["data_pedido"] > now:
        broken.add("data_impossivel")
    if table == "entregas" and row["data_prevista"] < row["created_at"].date():
        broken.add("data_impossivel")
    return broken


# ---------------------------------------------------------------------------
# seed
# ---------------------------------------------------------------------------


def test_seed_volume_per_table(seed_batch, seed_rows):
    config = SeedConfig()
    assert len(seed_rows["categorias"]) == 10
    assert len(seed_rows["produtos"]) == config.products
    assert len(seed_rows["clientes"]) == config.customers
    assert config.customers <= len(seed_rows["enderecos"]) <= 2 * config.customers
    assert len(seed_rows["pedidos"]) == config.orders
    assert config.orders <= len(seed_rows["itens_pedido"]) <= 4 * config.orders
    assert len(seed_rows["pagamentos"]) == config.orders
    assert 0 < len(seed_rows["entregas"]) <= config.orders
    assert not any(seed_batch.updates.values())


def test_seed_invalid_rate_is_close_to_8_percent(seed_batch, seed_rows):
    total = sum(len(rows) for rows in seed_rows.values())
    rate = len(seed_batch.problems) / total
    assert abs(rate - INVALID_RATE) < 0.01


def test_seed_injects_every_problem_kind(seed_batch):
    assert {p.kind for p in seed_batch.problems} == set(PROBLEM_KINDS)


def test_invalid_records_break_their_rule_and_valid_ones_break_none(seed_batch, seed_rows):
    for problem in seed_batch.problems:
        row = next(r for r in seed_rows[problem.table] if r["id"] == problem.id)
        assert problem.kind in broken_rules(problem.table, row, seed_rows, NOW), problem
    for table in TABLES:
        invalid = seed_batch.invalid_ids(table)
        for row in seed_rows[table]:
            if row["id"] not in invalid:
                assert not broken_rules(table, row, seed_rows, NOW), (table, row)


def test_each_invalid_record_has_a_single_problem(seed_batch):
    keys = [(p.table, p.id) for p in seed_batch.problems]
    assert len(keys) == len(set(keys))


def test_control_columns_are_present(seed_rows, incremental):
    _, batch = incremental
    for rows in (seed_rows, batch.inserts):
        for table in TABLES:
            for row in rows[table]:
                assert {"created_at", "updated_at", "deleted_at"} <= row.keys()
                assert row["created_at"] is not None


def test_ids_are_unique_per_table(seed_rows):
    for table in TABLES:
        ids = [r["id"] for r in seed_rows[table]]
        assert len(ids) == len(set(ids)), table


def test_valid_customers_have_unique_cpf(seed_batch, seed_rows):
    invalid = seed_batch.invalid_ids("clientes")
    cpfs = [cpf_digits(c["cpf"]) for c in seed_rows["clientes"] if c["id"] not in invalid]
    assert len(cpfs) == len(set(cpfs))


def test_same_seed_generates_same_data():
    config = SeedConfig(customers=30, products=10, orders=60)
    first = generate_seed(config, now=NOW, seed=1)
    second = generate_seed(config, now=NOW, seed=1)
    other = generate_seed(config, now=NOW, seed=2)
    assert first.inserts == second.inserts
    assert first.problems == second.problems
    assert first.inserts != other.inserts


def test_order_and_payment_status_are_consistent(seed_batch, seed_rows):
    invalid_orders = seed_batch.invalid_ids("pedidos")
    invalid_payments = seed_batch.invalid_ids("pagamentos")
    payments = {
        p["pedido_id"]: p for p in seed_rows["pagamentos"] if p["id"] not in invalid_payments
    }
    for order in seed_rows["pedidos"]:
        if order["id"] in invalid_orders or order["id"] not in payments:
            continue
        assert payments[order["id"]]["status"] in PAYMENT_STATUS_BY_ORDER[order["status"]]


def test_seed_leaves_open_orders_for_the_incremental(seed_rows):
    statuses = {o["status"] for o in seed_rows["pedidos"]}
    assert {"aguardando_pagamento", "pago", "enviado", "entregue", "cancelado"} <= statuses


def test_cpf_validation():
    assert cpf_is_valid("529.982.247-25")
    assert cpf_is_valid("52998224725")
    assert not cpf_is_valid("529.982.247-26")
    assert not cpf_is_valid("111.111.111-11")
    assert not cpf_is_valid(None)


# ---------------------------------------------------------------------------
# incremental
# ---------------------------------------------------------------------------


def test_incremental_ids_continue_after_existing_ones(seed_rows, incremental):
    _, batch = incremental
    for table in TABLES:
        existing = max((r["id"] for r in seed_rows[table]), default=0)
        assert all(r["id"] > existing for r in batch.inserts[table]), table


def test_incremental_creates_new_orders_awaiting_payment(incremental):
    _, batch = incremental
    config = IncrementalConfig()
    orders = batch.inserts["pedidos"]
    assert len(orders) == config.new_orders
    assert {o["status"] for o in orders} == {"aguardando_pagamento"}
    assert len(batch.inserts["clientes"]) == config.new_customers
    new_payments = batch.inserts["pagamentos"]
    assert len(new_payments) == config.new_orders
    assert {p["status"] for p in new_payments} == {"pendente"}


def test_incremental_order_status_never_regresses(seed_rows, incremental):
    _, batch = incremental
    before = {o["id"]: o["status"] for o in seed_rows["pedidos"]}
    updates = [u for u in batch.updates["pedidos"] if "status" in u]
    assert updates
    for update in updates:
        assert update["status"] in ALLOWED_ORDER_STATUS[before[update["id"]]]


def test_incremental_payment_status_never_regresses(seed_rows, incremental):
    _, batch = incremental
    before = {p["id"]: p["status"] for p in seed_rows["pagamentos"]}
    updates = [u for u in batch.updates["pagamentos"] if "status" in u]
    assert updates
    for update in updates:
        assert update["status"] in ALLOWED_PAYMENT_STATUS[before[update["id"]]]


def test_incremental_updates_only_existing_rows(seed_rows, incremental):
    _, batch = incremental
    for table in TABLES:
        existing = {r["id"] for r in seed_rows[table]}
        assert all(u["id"] in existing for u in batch.updates[table]), table


def test_incremental_soft_deletes_products_without_physical_delete(incremental):
    _, batch = incremental
    deleted = [u for u in batch.updates["produtos"] if u.get("deleted_at") is not None]
    assert len(deleted) == IncrementalConfig().discontinued_products
    assert all(u["deleted_at"] == LATER for u in deleted)
    assert not hasattr(batch, "deletes")


def test_incremental_does_not_sell_discontinued_products(incremental):
    _, batch = incremental
    deleted = {u["id"] for u in batch.updates["produtos"] if u.get("deleted_at") is not None}
    invalid = batch.invalid_ids("itens_pedido")
    for item in batch.inserts["itens_pedido"]:
        if item["id"] not in invalid:
            assert item["produto_id"] not in deleted


def test_incremental_invalid_rate_is_close_to_8_percent(incremental):
    _, batch = incremental
    total = sum(len(rows) for rows in batch.inserts.values())
    assert abs(len(batch.problems) / total - INVALID_RATE) < 0.02


def test_build_state_skips_closed_orders(seed_rows, incremental):
    state, _ = incremental
    statuses = {b["pedido"]["status"] for b in state.open_orders}
    assert statuses <= {"aguardando_pagamento", "pago", "enviado"}
    assert state.max_ids["pedidos"] == max(o["id"] for o in seed_rows["pedidos"])


def test_incremental_orders_are_not_older_than_existing_ones(seed_rows, incremental):
    _, batch = incremental
    last_existing = max(o["created_at"] for o in seed_rows["pedidos"])
    assert all(o["created_at"] >= last_existing for o in batch.inserts["pedidos"])
