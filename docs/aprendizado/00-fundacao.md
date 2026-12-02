# 00 · Fundação

## Contexto

A Etapa 0 prepara o ambiente de desenvolvimento e faz a validação tecnica do pipeline: o compute serverless do Databricks precisa se conectar com o Postgres (Supabase) que serve como fonte OLTP. Sem essa premissa, a ingestão via JDBC planejada para o notebook `01_bronze` não funciona.

Entregas da etapa:

- Ferramentas de linha de comando instaladas e autenticadas (Git, GitHub CLI, Databricks CLI, uv, Supabase CLI).
- Estrutura do repositório (`CLAUDE.md`, `.claude/`, `pyproject.toml`, `package.json`, `.env.example`, `.gitignore`, `README.md` e as pastas `generator/`, `notebooks/`, `jobs/`, `tests/`, `docs/`).
- Subagentes do Claude Code: verificador (modelo haiku) e documentador (modelo sonnet).
- Notebook `notebooks/00_teste_conexao.py`, que testa DNS e TCP do Databricks até o Supabase.

Ferramentas e versões:

| Ferramenta | Versão | Observação |
|---|---|---|
| git | 2.56 | Repositório iniciado com branch `main` |
| GitHub CLI | 2.106 | |
| Databricks CLI | 1.28 | Autenticação OAuth |
| uv | 0.13 | Python 3.12.16, fixado com `uv python pin 3.12` |
| Node / npm | 26.12 / 11.20 | Hospeda a Supabase CLI |
| Supabase CLI | 3.4.0 | devDependency, via `npx supabase` / `npx.cmd supabase` |

Docker não é usado: não há instância local do Supabase.

## Decisões

| Decisão | Escolha | Alternativas consideradas | Motivo |
|---|---|---|---|
| Plataforma Databricks | Free Edition | Free Trial; conta paga | Custo zero e sem expiração de créditos. |
| Instalação da Supabase CLI | devDependency do npm (`npm install supabase --save-dev`) | Scoop ou instalador global | A versão fica registrada em `package.json` e o projeto é reproduzível sem instalação no sistema |
| Supabase local | Não usar | Supabase local com Docker | O banco usado é o projeto hospedado; evita dependência de Docker |
| Versão do Python | 3.12 fixada via uv | Versão do sistema | Mesma versão do compute serverless do Databricks, reduzindo diferenças entre ambiente local e remoto |
| Formato de notebooks | Databricks source (`.py`) | `.ipynb` | Diffs legíveis no Git e revisão de código simples |
| Assistência de IA | Plugin oficial Databricks para Claude Code | Depender apenas do conhecimento do modelo | O assistente segue a documentação oficial atual da Databricks |
| Validação de rede | Testar conectividade antes de desenhar a ingestão | Assumir que a rede está liberada | Se o acesso fosse bloqueado, a alternativa seria extrair os dados fora do Databricks |
| Autenticação Databricks | OAuth (`auth login`) | Personal access token em arquivo | Nenhum token fica gravado em arquivo de configuração do projeto |

## Implementação

### 1. Autenticação no Databricks

```bash
databricks auth login --host <workspace-url> --profile ecommerce
databricks current-user me --profile ecommerce
```

### 2. Plugin oficial do Databricks para Claude Code

```bash
databricks aitools install
databricks aitools list
```

O comando instala skills do repositório `databricks/databricks-agent-skills`, habilita `"enabledPlugins": {"databricks@claude-plugins-official": true}` em `.claude/settings.json` e cria `.databricks/aitools/`, que é ignorado pelo Git. O segundo comando verifica a instalação.

### 3. Supabase CLI

```bash
npm init -y
npm install supabase --save-dev
npx supabase login
npx supabase init
```

O `init` gerou `supabase/config.jsonc`. Na CLI v3 o arquivo de configuração é `.jsonc`, e não `config.toml`. O `project_id` foi ajustado para `galahu-store`.

### 4. Git e Python

```bash
git init -b main
uv python pin 3.12
uv sync
```

### 5. Estrutura do repositório

- `CLAUDE.md`: instruções do projeto para o assistente.
- `.claude/settings.json`: allowlist de comandos de leitura e deny de leitura de arquivos `.env`.
- `.claude/agents/`: subagentes verificador (haiku) e documentador (sonnet).
- `pyproject.toml`, `package.json`, `.env.example`, `.gitignore`, `README.md`.
- Pastas `generator/`, `notebooks/`, `jobs/`, `tests/`, `docs/`.

### 6. Notebook de teste de conexão

O notebook `notebooks/00_teste_conexao.py` usa apenas a biblioteca `socket` e não precisa de credenciais. Para cada alvo:

1. `socket.getaddrinfo(host, None, socket.AF_INET)` verifica a resolução DNS (somente IPv4).
2. `socket.create_connection((host, porta), timeout=5)` tenta abrir a conexão TCP, sem enviar dados.

Alvos testados: `aws-0-sa-east-1.pooler.supabase.com` e `aws-1-sa-east-1.pooler.supabase.com`, nas portas 5432 (session pooler) e 6543 (transaction pooler), mais os controles `pypi.org:443` e `wikipedia.org:443`. O resultado é exibido em um DataFrame com `display`.

Envio ao workspace:

```bash
databricks workspace mkdirs /Users/<seu-email>/galahu-store/notebooks --profile ecommerce
databricks workspace import /Users/<seu-email>/galahu-store/notebooks/00_teste_conexao --file notebooks/00_teste_conexao.py --language PYTHON --format SOURCE --overwrite --profile ecommerce
```

Em seguida o notebook foi executado com Run all no compute serverless.

## Resultado

Teste de conexão executado em 29/11/2026 no workspace Free Edition:

| Host | Portas | DNS | TCP |
|---|---|---|---|
| `aws-0-sa-east-1.pooler.supabase.com` | 5432, 6543 | OK | OK |
| `aws-1-sa-east-1.pooler.supabase.com` | 5432, 6543 | OK | OK |
| `pypi.org` (controle) | 443 | OK | OK |
| `wikipedia.org` (controle) | 443 | OK | OK |

Conclusões:

- A rede está liberada e a ingestão via JDBC no `01_bronze` é viável.
- O controle `wikipedia.org`, relatado como bloqueado em relatos da comunidade de fevereiro de 2026, conectou. A restrição de saída documentada da Free Edition não bloqueou os hosts testados neste workspace. Esse comportamento deve ser validado empiricamente, pois pode mudar.
- O teste cobre apenas DNS e TCP. A autenticação e a leitura JDBC reais ficam para a Etapa 1.

## Problemas encontrados

### `npx` bloqueado no PowerShell

- **Erro:** `npx supabase init` falhou com a mensagem de que `npx.ps1` não pode ser carregado porque a execução de scripts está desabilitada.
- **Causa:** no PowerShell, `npx` executa o script `npx.ps1`, e a política de execução padrão do Windows (`Restricted`) bloqueia scripts `.ps1`.
- **Solução:** usar `npx.cmd supabase ...`, que não é script do PowerShell, sem alterar a política de execução.

## Referências

- Limitações da Databricks Free Edition: https://docs.databricks.com/aws/en/getting-started/free-edition-limitations
- Autenticação da Databricks CLI: https://docs.databricks.com/aws/en/dev-tools/cli/authentication
- Supabase CLI, primeiros passos: https://supabase.com/docs/guides/local-development/cli/getting-started
- uv: https://docs.astral.sh/uv/
- PowerShell Execution Policies: https://learn.microsoft.com/powershell/module/microsoft.powershell.core/about/about_execution_policies
- Databricks agent skills: https://github.com/databricks/databricks-agent-skills
