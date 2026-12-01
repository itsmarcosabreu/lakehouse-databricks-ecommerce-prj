"""Geração dos registros da Galahu Store em memória.

Nada aqui acessa o banco. As funções recebem a configuração, o instante de
referência e a semente aleatória, e devolvem um ``Batch`` com as linhas a
inserir e a atualizar. A escrita fica em ``generator.db``.

Ciclo de vida de um pedido (sem regressão de status):

    aguardando_pagamento -> pago -> enviado -> entregue
             |               |        |
             +---------------+--------+--> cancelado

A etapa do cancelamento fica registrada em pagamentos e entregas:

- cancelado aguardando pagamento: pagamento ``recusado``, sem entrega.
- cancelado depois de pago: pagamento ``estornado``, entrega com ``deleted_at``.
- cancelado depois de enviado: pagamento ``estornado``, entrega ``devolvida``.
"""

from __future__ import annotations

import copy
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from faker import Faker

from generator import catalog
from generator.dirt import Problem, apply_dirt

# Horário de Brasília (sem horário de verão desde 2019).
BRT = timezone(timedelta(hours=-3))

# Ordem de inserção: cadastros antes das transações.
TABLES = (
    "categorias",
    "produtos",
    "clientes",
    "enderecos",
    "pedidos",
    "itens_pedido",
    "pagamentos",
    "entregas",
)

OPEN_STATUSES = ("aguardando_pagamento", "pago", "enviado")

CENTS = Decimal("0.01")
FREE_SHIPPING_FROM = Decimal("500.00")


@dataclass(frozen=True)
class SeedConfig:
    customers: int = 500
    products: int = 150
    orders: int = 2000
    days: int = 180


@dataclass(frozen=True)
class IncrementalConfig:
    new_customers: int = 20
    new_orders: int = 150
    advance_probability: float = 0.5
    discontinued_products: int = 2
    price_changes: int = 5


@dataclass
class Batch:
    """Linhas a gravar e problemas injetados (por tabela e id)."""

    inserts: dict[str, list[dict]]
    updates: dict[str, list[dict]] = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)

    def invalid_ids(self, table: str) -> set[int]:
        return {p.id for p in self.problems if p.table == table}


@dataclass
class State:
    """O que o modo incremental precisa saber do banco."""

    max_ids: dict[str, int]
    addresses: list[dict]
    products: list[dict]
    open_orders: list[dict]
    last_order_at: datetime | None = None


class _Ids:
    def __init__(self, max_ids: dict[str, int]):
        self._next = {table: max_ids.get(table, 0) + 1 for table in TABLES}

    def next(self, table: str) -> int:
        value = self._next[table]
        self._next[table] += 1
        return value


# ---------------------------------------------------------------------------
# Construção das linhas
# ---------------------------------------------------------------------------


def _faker(seed: int | None) -> Faker:
    fake = Faker("pt_BR")
    fake.seed_instance(seed)
    return fake


def _money(value) -> Decimal:
    return Decimal(str(value)).quantize(CENTS)


def _between(rng: random.Random, start: datetime, end: datetime) -> datetime:
    seconds = max((end - start).total_seconds(), 0)
    return start + timedelta(seconds=rng.uniform(0, seconds))


def _control(at: datetime) -> dict:
    return {"created_at": at, "updated_at": at, "deleted_at": None}


def _make_categories(ids: _Ids, at: datetime) -> list[dict]:
    return [
        {"id": ids.next("categorias"), "nome": name, **_control(at)}
        for name in catalog.CATEGORIES
    ]


def _make_product(ids: _Ids, rng: random.Random, categories: list[dict], at: datetime) -> dict:
    category = rng.choice(categories)
    spec = catalog.CATEGORIES[category["nome"]]
    brand, model = rng.choice(spec.models)
    low, high = spec.price_range
    return {
        "id": ids.next("produtos"),
        "categoria_id": category["id"],
        "nome": f"{brand} {model} {rng.randint(2, 9)}{rng.choice(catalog.MODEL_SUFFIXES)}",
        "marca": brand,
        "preco": _money(int(rng.uniform(low, high)) + 0.90),
        "estoque": rng.randint(0, 200),
        **_control(at),
    }


def _make_customer(ids: _Ids, rng: random.Random, fake: Faker, at: datetime) -> dict:
    cpf = fake.unique.cpf()
    if rng.random() < 0.5:
        # Formato variado, padronizado na Silver (não conta como inválido).
        cpf = cpf.replace(".", "").replace("-", "")
    return {
        "id": ids.next("clientes"),
        "nome": fake.name(),
        "cpf": cpf,
        "email": fake.unique.email(),
        "telefone": fake.cellphone_number(),
        "data_nascimento": (at - timedelta(days=rng.randint(18 * 365, 75 * 365))).date(),
        **_control(at),
    }


def _make_address(ids: _Ids, rng: random.Random, fake: Faker, customer: dict) -> dict:
    uf = rng.choices(tuple(catalog.UF_WEIGHTS), weights=tuple(catalog.UF_WEIGHTS.values()))[0]
    return {
        "id": ids.next("enderecos"),
        "cliente_id": customer["id"],
        "logradouro": fake.street_name(),
        "numero": fake.building_number(),
        "complemento": f"Apto {rng.randint(1, 300)}" if rng.random() < 0.3 else None,
        "bairro": fake.bairro(),
        "cidade": fake.city(),
        # Caixa variada, padronizada na Silver (não conta como inválido).
        "uf": uf.lower() if rng.random() < 0.05 else uf,
        "cep": fake.postcode(),
        **_control(customer["created_at"]),
    }


def _make_customers(
    ids: _Ids, rng: random.Random, fake: Faker, count: int, start: datetime, end: datetime
) -> tuple[list[dict], list[dict]]:
    customers, addresses = [], []
    for at in sorted(_between(rng, start, end) for _ in range(count)):
        customer = _make_customer(ids, rng, fake, at)
        customers.append(customer)
        addresses.append(_make_address(ids, rng, fake, customer))
        if rng.random() < 0.2:
            addresses.append(_make_address(ids, rng, fake, customer))
    return customers, addresses


def _make_order(
    ids: _Ids, rng: random.Random, address: dict, products: list[dict], at: datetime
) -> tuple[dict, list[dict]]:
    order_id = ids.next("pedidos")
    size = min(rng.choices((1, 2, 3, 4), weights=(50, 30, 15, 5))[0], len(products))
    items = [
        {
            "id": ids.next("itens_pedido"),
            "pedido_id": order_id,
            "produto_id": product["id"],
            "quantidade": rng.choices((1, 2, 3), weights=(80, 15, 5))[0],
            "preco_unitario": product["preco"],
            **_control(at),
        }
        for product in rng.sample(products, size)
    ]
    subtotal = sum((i["quantidade"] * i["preco_unitario"] for i in items), Decimal("0.00"))
    shipping = Decimal("0.00") if subtotal >= FREE_SHIPPING_FROM else _money(rng.uniform(15, 60))
    order = {
        "id": order_id,
        "cliente_id": address["cliente_id"],
        "endereco_id": address["id"],
        "status": "aguardando_pagamento",
        "data_pedido": at,
        "valor_frete": shipping,
        "valor_total": subtotal + shipping,
        **_control(at),
    }
    method = rng.choices(catalog.PAYMENT_METHODS, weights=catalog.PAYMENT_WEIGHTS)[0]
    payment = {
        "id": ids.next("pagamentos"),
        "pedido_id": order_id,
        "metodo": method,
        "status": "pendente",
        "valor": order["valor_total"],
        "parcelas": rng.randint(1, 10) if method == "cartao_credito" else 1,
        "data_pagamento": None,
        **_control(at),
    }
    bundle = {"pedido": order, "pagamento": payment, "entrega": None, "uf": address["uf"]}
    return bundle, items


def _make_orders(
    ids: _Ids,
    rng: random.Random,
    count: int,
    addresses: list[dict],
    products: list[dict],
    start: datetime,
    end: datetime,
) -> list[tuple[dict, list[dict]]]:
    """Cria pedidos em ordem cronológica, para que o id cresça com a data."""
    slots = []
    for _ in range(count):
        address = rng.choice(addresses)
        slots.append((_between(rng, max(start, address["created_at"]), end), address))
    slots.sort(key=lambda slot: slot[0])
    return [_make_order(ids, rng, address, products, at) for at, address in slots]


# ---------------------------------------------------------------------------
# Ciclo de vida do pedido
# ---------------------------------------------------------------------------


def _next_event(status: str, rng: random.Random) -> str | None:
    if status == "aguardando_pagamento":
        return "pagar" if rng.random() < 0.85 else "cancelar"
    if status == "pago":
        return "enviar" if rng.random() < 0.95 else "cancelar"
    if status == "enviado":
        return "entregar" if rng.random() < 0.97 else "cancelar"
    return None


def _event_delay(event: str, bundle: dict, rng: random.Random) -> timedelta:
    if event == "pagar":
        return timedelta(hours=rng.uniform(0.1, 48))
    if event == "enviar":
        return timedelta(days=rng.uniform(0.5, 3))
    if event == "entregar":
        delivery = bundle["entrega"]
        available = max((delivery["data_prevista"] - delivery["data_envio"].date()).days, 1)
        if rng.random() < catalog.LATE_PROBABILITY[catalog.region(bundle["uf"])]:
            return timedelta(days=available + rng.randint(1, 7))
        return timedelta(days=rng.uniform(1, available))
    return timedelta(days=rng.uniform(0.5, 5))


def _apply_event(bundle: dict, event: str, at: datetime, ids: _Ids, rng: random.Random) -> None:
    order, payment, delivery = bundle["pedido"], bundle["pagamento"], bundle["entrega"]
    touched = [order]
    if event == "pagar":
        order["status"] = "pago"
        payment.update(status="aprovado", data_pagamento=at)
        deadline = catalog.DELIVERY_DAYS[catalog.region(bundle["uf"])]
        bundle["entrega"] = {
            "id": ids.next("entregas"),
            "pedido_id": order["id"],
            "transportadora": rng.choice(catalog.CARRIERS),
            "codigo_rastreio": None,
            "status": "aguardando_envio",
            "data_envio": None,
            "data_prevista": (at + timedelta(days=deadline)).date(),
            "data_entrega": None,
            **_control(at),
        }
        touched.append(payment)
    elif event == "enviar":
        order["status"] = "enviado"
        delivery.update(
            status="em_transito",
            data_envio=at,
            codigo_rastreio=f"{rng.choice(('AA', 'QB', 'PM'))}{rng.randint(10**8, 10**9 - 1)}BR",
        )
        touched.append(delivery)
    elif event == "entregar":
        order["status"] = "entregue"
        delivery.update(status="entregue", data_entrega=at)
        touched.append(delivery)
    elif event == "cancelar":
        previous = order["status"]
        order["status"] = "cancelado"
        payment["status"] = "recusado" if previous == "aguardando_pagamento" else "estornado"
        touched.append(payment)
        if delivery is not None and previous == "pago":
            delivery["deleted_at"] = at
            touched.append(delivery)
        elif delivery is not None and previous == "enviado":
            delivery["status"] = "devolvida"
            touched.append(delivery)
    for row in touched:
        row["updated_at"] = at


def _simulate(bundle: dict, now: datetime, ids: _Ids, rng: random.Random) -> None:
    """Avança o pedido pelos eventos cujo horário já passou."""
    at = bundle["pedido"]["data_pedido"]
    while (event := _next_event(bundle["pedido"]["status"], rng)) is not None:
        at = at + _event_delay(event, bundle, rng)
        if at > now:
            break
        _apply_event(bundle, event, at, ids, rng)


# ---------------------------------------------------------------------------
# Modos
# ---------------------------------------------------------------------------


def generate_seed(
    config: SeedConfig = SeedConfig(), now: datetime | None = None, seed: int | None = None
) -> Batch:
    """Carga inicial: catálogo, clientes e pedidos dos últimos ``config.days`` dias."""
    now = now or datetime.now(BRT)
    rng, fake, ids = random.Random(seed), _faker(seed), _Ids({})
    start = now - timedelta(days=config.days)
    rows: dict[str, list[dict]] = {table: [] for table in TABLES}

    catalog_at = start - timedelta(days=30)
    rows["categorias"] = _make_categories(ids, catalog_at)
    rows["produtos"] = [
        _make_product(ids, rng, rows["categorias"], catalog_at) for _ in range(config.products)
    ]
    rows["clientes"], rows["enderecos"] = _make_customers(
        ids, rng, fake, config.customers, start - timedelta(days=90), now - timedelta(days=1)
    )

    orders = _make_orders(ids, rng, config.orders, rows["enderecos"], rows["produtos"], start, now)
    for bundle, items in orders:
        _simulate(bundle, now, ids, rng)
        rows["pedidos"].append(bundle["pedido"])
        rows["itens_pedido"].extend(items)
        rows["pagamentos"].append(bundle["pagamento"])
        if bundle["entrega"] is not None:
            rows["entregas"].append(bundle["entrega"])

    problems = apply_dirt(rows, rng, now)
    return Batch(inserts=rows, updates={table: [] for table in TABLES}, problems=problems)


def _latest_by_order(rows: list[dict]) -> dict[int, dict]:
    latest: dict[int, dict] = {}
    for row in sorted(rows, key=lambda r: r["id"]):
        latest[row["pedido_id"]] = row
    return latest


def build_state(tables: dict[str, list[dict]]) -> State:
    """Resume as tabelas de origem no que o modo incremental precisa.

    Considera só cadastros ativos e coerentes (sem ``deleted_at``, sem
    referência órfã, preço positivo) como base para novos pedidos.
    """
    tables = copy.deepcopy(tables)
    for table in TABLES:
        tables.setdefault(table, [])
        tables[table].sort(key=lambda r: r["id"])

    max_ids = {table: max((r["id"] for r in tables[table]), default=0) for table in TABLES}
    customers = {c["id"] for c in tables["clientes"] if c["deleted_at"] is None}
    categories = {c["id"] for c in tables["categorias"] if c["deleted_at"] is None}
    addresses_by_id = {a["id"]: a for a in tables["enderecos"]}

    addresses = [
        a for a in tables["enderecos"]
        if a["deleted_at"] is None and a["cliente_id"] in customers
    ]
    products = [
        p for p in tables["produtos"]
        if p["deleted_at"] is None
        and p["categoria_id"] in categories
        and p["preco"] is not None
        and p["preco"] > 0
    ]

    payments = _latest_by_order(tables["pagamentos"])
    deliveries = _latest_by_order(tables["entregas"])
    open_orders = []
    for order in tables["pedidos"]:
        if order["status"] not in OPEN_STATUSES or order["deleted_at"] is not None:
            continue
        if order["id"] not in payments:
            continue
        address = addresses_by_id.get(order["endereco_id"])
        open_orders.append({
            "pedido": order,
            "pagamento": payments[order["id"]],
            "entrega": deliveries.get(order["id"]),
            "uf": address["uf"] if address else None,
        })

    last_order_at = max((o["created_at"] for o in tables["pedidos"]), default=None)
    return State(
        max_ids=max_ids,
        addresses=addresses,
        products=products,
        open_orders=open_orders,
        last_order_at=last_order_at,
    )


def _diff(before: dict, after: dict) -> dict:
    return {key: value for key, value in after.items() if before.get(key) != value}


def generate_incremental(
    state: State,
    config: IncrementalConfig = IncrementalConfig(),
    now: datetime | None = None,
    seed: int | None = None,
) -> Batch:
    """Carga incremental: avança pedidos abertos, cria clientes e pedidos novos e
    altera o catálogo (produtos descontinuados por ``deleted_at`` e reajustes)."""
    now = now or datetime.now(BRT)
    rng, fake, ids = random.Random(seed), _faker(seed), _Ids(state.max_ids)
    inserts: dict[str, list[dict]] = {table: [] for table in TABLES}
    updates: dict[str, list[dict]] = {table: [] for table in TABLES}

    # Catálogo: descontinuar (soft delete) e reajustar preços.
    products = copy.deepcopy(state.products)
    changed = rng.sample(
        products, min(config.discontinued_products + config.price_changes, len(products))
    )
    discontinued = changed[: config.discontinued_products]
    for product in discontinued:
        updates["produtos"].append({"id": product["id"], "deleted_at": now, "updated_at": now})
    for product in changed[config.discontinued_products :]:
        product["preco"] = _money(product["preco"] * Decimal(str(rng.uniform(0.9, 1.1))))
        updates["produtos"].append({"id": product["id"], "preco": product["preco"], "updated_at": now})
    discontinued_ids = {p["id"] for p in discontinued}
    available_products = [p for p in products if p["id"] not in discontinued_ids]

    # Pedidos abertos: no máximo um passo por execução.
    for bundle in copy.deepcopy(state.open_orders):
        if rng.random() >= config.advance_probability:
            continue
        event = _next_event(bundle["pedido"]["status"], rng)
        if event in ("enviar", "entregar") and bundle["entrega"] is None:
            continue
        before = copy.deepcopy(bundle)
        _apply_event(bundle, event, now, ids, rng)
        for table, key in (("pedidos", "pedido"), ("pagamentos", "pagamento"), ("entregas", "entrega")):
            old, new = before[key], bundle[key]
            if new is None:
                continue
            if old is None:
                inserts[table].append(new)
            elif changes := _diff(old, new):
                updates[table].append({"id": new["id"], **changes})

    # Clientes e pedidos novos.
    # Janela das últimas 24 h, sem voltar antes do último pedido gravado,
    # para que o id continue crescendo com a data do pedido.
    start = now - timedelta(days=1)
    if state.last_order_at is not None:
        start = min(max(start, state.last_order_at), now)
    customers, addresses = _make_customers(ids, rng, fake, config.new_customers, start, now)
    inserts["clientes"].extend(customers)
    inserts["enderecos"].extend(addresses)
    if available_products and (state.addresses or addresses):
        orders = _make_orders(
            ids, rng, config.new_orders, state.addresses + addresses, available_products, start, now
        )
        for bundle, items in orders:
            inserts["pedidos"].append(bundle["pedido"])
            inserts["itens_pedido"].extend(items)
            inserts["pagamentos"].append(bundle["pagamento"])

    problems = apply_dirt(inserts, rng, now)
    return Batch(inserts=inserts, updates=updates, problems=problems)
