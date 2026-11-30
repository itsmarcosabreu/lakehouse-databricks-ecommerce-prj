-- Tabelas de origem (OLTP) da Galahu Store.
--
-- Sem FKs nem CHECKs, de propósito: registros órfãos, valores negativos e
-- datas inconsistentes chegam ao lakehouse e são tratados na camada Silver.
--
-- Colunas de controle em todas as tabelas:
--   created_at  momento de negócio em que o registro foi criado
--   updated_at  momento da última gravação; mantido pelo trigger e usado
--               como watermark da ingestão incremental
--   deleted_at  soft delete; nenhuma linha é apagada fisicamente

-- ---------------------------------------------------------------------------
-- updated_at automático
-- ---------------------------------------------------------------------------
-- Dispara em INSERT e UPDATE: updated_at sempre reflete o momento da gravação,
-- mesmo que o gerador envie outro valor. Assim nenhuma linha nova fica com
-- updated_at abaixo da watermark já lida pela Bronze.
create or replace function public.definir_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    new.updated_at := now();
    return new;
end;
$$;

-- ---------------------------------------------------------------------------
-- Cadastros
-- ---------------------------------------------------------------------------
create table public.categorias (
    id          bigint primary key,
    nome        text,
    created_at  timestamptz not null default now(),
    updated_at  timestamptz not null default now(),
    deleted_at  timestamptz
);

create table public.produtos (
    id            bigint primary key,
    categoria_id  bigint,
    nome          text,
    marca         text,
    preco         numeric(12, 2),
    estoque       integer,
    created_at    timestamptz not null default now(),
    updated_at    timestamptz not null default now(),
    deleted_at    timestamptz
);

create table public.clientes (
    id               bigint primary key,
    nome             text,
    cpf              text,
    email            text,
    telefone         text,
    data_nascimento  date,
    created_at       timestamptz not null default now(),
    updated_at       timestamptz not null default now(),
    deleted_at       timestamptz
);

create table public.enderecos (
    id           bigint primary key,
    cliente_id   bigint,
    logradouro   text,
    numero       text,
    complemento  text,
    bairro       text,
    cidade       text,
    uf           text,
    cep          text,
    created_at   timestamptz not null default now(),
    updated_at   timestamptz not null default now(),
    deleted_at   timestamptz
);

-- ---------------------------------------------------------------------------
-- Transações
-- ---------------------------------------------------------------------------
-- status do pedido: aguardando_pagamento, pago, enviado, entregue, cancelado
create table public.pedidos (
    id           bigint primary key,
    cliente_id   bigint,
    endereco_id  bigint,
    status       text,
    data_pedido  timestamptz,
    valor_frete  numeric(12, 2),
    valor_total  numeric(12, 2),
    created_at   timestamptz not null default now(),
    updated_at   timestamptz not null default now(),
    deleted_at   timestamptz
);

create table public.itens_pedido (
    id              bigint primary key,
    pedido_id       bigint,
    produto_id      bigint,
    quantidade      integer,
    preco_unitario  numeric(12, 2),
    created_at      timestamptz not null default now(),
    updated_at      timestamptz not null default now(),
    deleted_at      timestamptz
);

-- status do pagamento: pendente, aprovado, recusado, estornado
create table public.pagamentos (
    id              bigint primary key,
    pedido_id       bigint,
    metodo          text,
    status          text,
    valor           numeric(12, 2),
    parcelas        integer,
    data_pagamento  timestamptz,
    created_at      timestamptz not null default now(),
    updated_at      timestamptz not null default now(),
    deleted_at      timestamptz
);

-- status da entrega: aguardando_envio, em_transito, entregue, devolvida
create table public.entregas (
    id              bigint primary key,
    pedido_id       bigint,
    transportadora  text,
    codigo_rastreio text,
    status          text,
    data_envio      timestamptz,
    data_prevista   date,
    data_entrega    timestamptz,
    created_at      timestamptz not null default now(),
    updated_at      timestamptz not null default now(),
    deleted_at      timestamptz
);

-- ---------------------------------------------------------------------------
-- Triggers, índices de watermark e RLS
-- ---------------------------------------------------------------------------
-- O índice em updated_at acelera o filtro incremental da Bronze.
-- RLS ligado sem políticas bloqueia a API pública (chave anon) do Supabase;
-- a conexão Postgres do dono das tabelas continua com acesso.
do $$
declare
    tabela text;
begin
    foreach tabela in array array[
        'categorias', 'produtos', 'clientes', 'enderecos',
        'pedidos', 'itens_pedido', 'pagamentos', 'entregas'
    ]
    loop
        execute format(
            'create trigger trg_%1$s_updated_at
                 before insert or update on public.%1$I
                 for each row execute function public.definir_updated_at()',
            tabela
        );
        execute format(
            'create index idx_%1$s_updated_at on public.%1$I (updated_at)',
            tabela
        );
        execute format('alter table public.%I enable row level security', tabela);
    end loop;
end;
$$;
