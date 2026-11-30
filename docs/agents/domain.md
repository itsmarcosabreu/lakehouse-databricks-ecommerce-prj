# Documentação de domínio

Como as skills de engenharia devem usar a documentação de domínio deste repositório. Layout: **contexto único**.

## Antes de explorar, leia

- **`docs/glossario.md`**: o glossário do projeto, em português, mantido ao final de cada etapa. Ele substitui o `GLOSSARY.md` na raiz que as skills procuram por padrão.
- **`docs/adr/`**: ADRs que tocam a área em que você vai trabalhar.
- **`CLAUDE.md`**: a seção "Decisões de arquitetura" registra as decisões já tomadas.

Se algum desses arquivos não existir, **siga em silêncio**: não aponte a ausência nem sugira criá-los. O `/domain-modeling` os cria quando termos ou decisões forem de fato resolvidos.

## Estrutura

```
/
├── CLAUDE.md
└── docs/
    ├── glossario.md
    └── adr/
        └── 0001-<decisao>.md
```

## Use o vocabulário do glossário

Ao nomear um conceito do domínio (título de issue, proposta, nome de teste), use o termo como definido em `docs/glossario.md`. Se o conceito ainda não estiver lá, ou você está inventando linguagem que o projeto não usa, ou há uma lacuna real a registrar.

## Aponte conflitos com ADRs e decisões

Se a sua saída contradiz um ADR ou uma decisão do `CLAUDE.md`, diga isso explicitamente em vez de sobrescrever em silêncio. O `CLAUDE.md` exige discutir mudanças de arquitetura antes de implementar.
