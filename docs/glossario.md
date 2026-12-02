# Glossário

Termos técnicos usados no projeto, em ordem alfabética. Atualizado ao final de cada etapa.

| Termo | Definição |
|---|---|
| Agregação condicional | Agregação que conta ou soma só as linhas que atendem a uma condição, com `count_if` ou `sum(case when ... then ... else 0 end)`; permite várias medidas por situação em uma única passagem |
| AI/BI Dashboard | Recurso de dashboards do Databricks, com datasets em SQL, widgets e filtros; aqui, "Galahu Store · Painel comercial", criado pela CLI (`lakeview`) sobre a Gold |
| Append | Modo de escrita que acrescenta linhas à tabela sem alterar as existentes; usado pela Bronze, que guarda cada versão como chegou |
| Carga completa | Leitura de todas as linhas da origem; a Bronze a faz na primeira execução, quando ainda não há watermark |
| Carga incremental | Execução do gerador sobre dados já existentes: avança pedidos abertos, cria clientes e pedidos novos e altera o catálogo (`python -m generator incremental`) |
| Catálogo | Primeiro nível do namespace de três níveis do Unity Catalog (`catálogo.schema.tabela`); aqui, `ecommerce` |
| Claude Code | Assistente de programação da Anthropic que trabalha no terminal; aqui, usado em todo o desenvolvimento, com skills, subagentes e o plugin da Databricks |
| CLAUDE.md | Arquivo de instruções do projeto que o Claude Code lê em toda sessão: contexto, decisões de arquitetura, convenções, segurança e fluxo de trabalho |
| CLI | *Command-Line Interface*: programa operado por comandos no terminal (aqui: Databricks CLI, Supabase CLI, GitHub CLI) |
| Code review | Revisão do código antes do commit; aqui, com a skill `/code-review`, que classifica os achados como *important* ou *nit* |
| Coluna de controle | Coluna de metadados adicionada pela ingestão, fora do modelo de negócio; na Bronze, `_ingerido_em` e `_tabela_origem` |
| Consulta SQL de exemplo (Genie) | Par pergunta e SQL cadastrado no espaço (`example_question_sqls`) que serve de referência para o Genie; SQL escrito como texto na instrução não tem esse efeito |
| Credenciais embutidas | Opção de publicação do dashboard (`--embed-credentials`) em que as consultas rodam com as credenciais de quem publicou, e quem o abre não precisa de acesso direto às tabelas |
| Dataset (dashboard) | Consulta SQL que alimenta os widgets de um dashboard; aqui, 5 datasets sobre a Gold, em grão de pedido, item ou dia, para que os filtros recortem antes da agregação |
| Deduplicação | Manter uma única linha por chave; a Silver mantém a versão de maior `updated_at`, com desempate por `_ingerido_em` |
| Default Storage | Armazenamento gerenciado pelo Databricks usado pelos catálogos quando o metastore não tem storage root, como na Free Edition; o `CREATE CATALOG` em SQL serverless sem local cria o catálogo nele |
| Delta Lake / tabela Delta | Formato de armazenamento de tabelas do Databricks, com transações ACID e histórico de versões (`describe history`); formato das tabelas do medalhão |
| depends_on | Campo de uma tarefa do Job que lista as tarefas que devem terminar antes dela; com `run_if` padrão (`ALL_SUCCESS`), a tarefa só roda se todas tiveram sucesso |
| devDependency | Dependência do `package.json` usada apenas no desenvolvimento; instalada com `npm install <pacote> --save-dev` |
| Dimensão | Tabela do modelo estrela com os atributos descritivos usados para filtrar e agrupar os fatos (cliente, produto, data); aqui guarda o valor atual de cada registro |
| DNS | *Domain Name System*: serviço que traduz o nome de um host em endereço IP |
| Execution Policy | Política do PowerShell que controla a execução de scripts `.ps1`; o padrão `Restricted` bloqueia todos |
| Fato | Tabela do modelo estrela com os eventos de negócio e suas medidas, ligada às dimensões por chaves; aqui, `fato_pedidos` e `fato_itens_pedido` |
| Free Edition | Edição gratuita e sem prazo do Databricks, com compute serverless e limites de uso e de acesso de saída à internet |
| Genie (espaço Genie) | Recurso do Databricks que responde perguntas em linguagem natural gerando e executando SQL sobre tabelas do Unity Catalog; aqui, o espaço "Galahu Store - Agent", sobre as 7 tabelas da Gold |
| Grão | O que representa uma linha de uma tabela de fatos ou agregada (por exemplo, um pedido, um item, ou UF × dia da entrega); definido antes das colunas |
| Instrução de texto (Genie) | Orientação em texto (`text_instructions`) com as regras de negócio que o Genie segue ao gerar SQL; o espaço aceita no máximo 1 item. Diferente da descrição, que é exibida aos usuários |
| Integridade referencial | Garantia de que toda chave estrangeira aponta para um registro existente; a origem não a impõe, e a Silver a verifica e a auditoria a confere |
| JDBC | *Java Database Connectivity*: interface padrão para acessar bancos relacionais; o Spark a usa (`spark.read.format("jdbc")`) para ler o Postgres do Supabase |
| Job (Databricks) | Recurso de orquestração do Databricks que executa tarefas em uma ordem definida; aqui, `pipeline_ecommerce`, definido em `jobs/pipeline_ecommerce.json` e criado pela CLI |
| Label de triagem | Label do GitHub que indica quem executa o ticket: `ready-for-agent` (o assistente implementa) ou `ready-for-human` (implementação manual) |
| MCP | *Model Context Protocol*: protocolo que conecta o assistente a serviços externos; aqui, o MCP do Supabase, usado para conferir dados na origem |
| MERGE (upsert) | Comando SQL que, em uma única transação, insere chaves novas, atualiza as existentes e pode excluir as ausentes da origem; aplica a Silver e a quarentena |
| Migration | Arquivo SQL versionado que altera o schema do banco; aplicado com `npx supabase db push` |
| Modelo estrela | Modelo dimensional em que tabelas de fatos, no centro, se ligam a dimensões ao redor; é o modelo da camada Gold |
| Modo ANSI / DIVIDE_BY_ZERO | Modo do Spark SQL em que operações inválidas geram erro em vez de `NULL`; a divisão por zero falha com `DIVIDE_BY_ZERO`, mesmo que o grupo seja filtrado depois por `HAVING` |
| OAuth | Protocolo de autorização em que o login é feito pelo navegador e a CLI recebe um token temporário, sem guardar senha ou token fixo em arquivo |
| OLTP | *Online Transaction Processing*: banco de dados do sistema operacional (vendas, cadastros), otimizado para muitas escritas pequenas. Aqui, o Supabase |
| Plugin (Claude Code) | Pacote de skills, agentes e configurações instalado no Claude Code; aqui, o plugin oficial da Databricks (`databricks aitools install`) |
| Pooler (Supabase) | Intermediário de conexões do Postgres no Supabase. Porta 5432: session pooler; porta 6543: transaction pooler |
| Profile (Databricks CLI) | Configuração nomeada de conexão com um workspace, salva em `~/.databrickscfg` |
| Quarentena | Destino dos registros reprovados nas regras de validação da Silver, separados dos dados válidos para consulta e correção. É em cascata: o filho cujo pai foi rejeitado também vai para a quarentena, com o motivo `referencia_rejeitada` (distinto de `referencia_orfa`, pai inexistente) |
| Reconciliação | Conferência de que as contagens batem entre as camadas: chaves distintas da Bronze iguais a Silver mais quarentena em cada tabela (o notebook da Silver falha se não fechar), e Gold igual à Silver; a auditoria repete essas checagens de forma independente |
| Referência órfã | Chave que aponta para um registro inexistente (por exemplo, `cliente_id` sem cliente correspondente); o gerador usa ids a partir de 900.000.000 |
| RLS (Row Level Security) | Recurso do Postgres que filtra o acesso por linha via políticas; habilitado sem políticas, bloqueia a API pública do Supabase mas não o dono das tabelas |
| Schema | Segundo nível do namespace do Unity Catalog, dentro de um catálogo; aqui, `bronze`, `silver` e `gold` |
| Secret scope | Coleção nomeada de segredos do Databricks, lida com `dbutils.secrets.get`; valores impressos aparecem como `[REDACTED]` |
| Seed (carga inicial) | Primeira carga do gerador, com catálogo, clientes e pedidos dos últimos 180 dias; só roda com as tabelas vazias (`python -m generator seed`) |
| Serverless | Compute gerenciado pelo provedor, sem provisionar clusters; na Free Edition roda notebooks e consultas |
| Skill | Conjunto de instruções que o Claude Code carrega para um tipo de tarefa, chamado por `/nome` ou automaticamente; por exemplo `/to-spec`, `/implement` e `databricks-core` |
| Soft delete | Exclusão lógica: a linha é marcada em `deleted_at` em vez de removida, e a mudança é capturada pela ingestão incremental |
| Spec | Especificação do projeto (issue #2): problema, solução, histórias de usuário e decisões de implementação e de teste; gerada com `/to-spec` |
| SQL Warehouse | Recurso de compute do Databricks para consultas SQL; na Free Edition apenas o tamanho 2X-Small |
| Subagente | Agente com instruções, modelo e ferramentas próprios, chamado pela sessão principal para uma tarefa delimitada; aqui, `verificador` (Haiku) e `documentador` (Sonnet), em `.claude/agents/` |
| Tabela agregada | Tabela que resume um fato em um grão maior, com contagens e somas prontas para consulta; aqui, `agg_entregas` |
| Tabela calendário | Tabela com um dia por linha, usada para garantir que séries não tenham buracos; a `agg_vendas_diarias` a obtém da `dim_data`, cortada entre o primeiro e o último dia com pedido, e junta as vendas com `left join` e `coalesce` |
| Tabela gerenciada | Tabela cujos dados e metadados são administrados pelo Unity Catalog, que decide o local de armazenamento; criada com `saveAsTable` sem caminho |
| Tarefa (task) | Unidade de execução de um Job, identificada por `task_key`; aqui, uma tarefa de notebook por camada (bronze, silver, gold, auditoria) |
| TCP | *Transmission Control Protocol*: protocolo de conexão confiável sobre o qual o Postgres e o JDBC trafegam |
| Temp view | View temporária (`create or replace temp view`) que existe só durante a sessão do notebook e não grava dados; a auditoria a usa para reunir as checagens sem criar tabelas |
| Ticket médio | Valor médio dos pedidos faturados (`avg(valor_total)`), calculado por UF na pergunta 2 |
| Trigger | Função executada automaticamente pelo banco em eventos de INSERT ou UPDATE; aqui, `definir_updated_at` força `updated_at = now()` |
| try_divide | Função SQL que divide a por b e devolve `NULL` quando b é zero, em vez de gerar erro no modo ANSI; alternativa: `a / nullif(b, 0)` |
| Unity Catalog | Camada de governança do Databricks que organiza dados em catálogo, schema e tabela e centraliza permissões e metadados |
| uv | Gerenciador de pacotes e de versões do Python; fixa a versão com `uv python pin` e instala dependências com `uv sync` |
| Watermark | Marca do maior `updated_at` já ingerido; a leitura incremental traz apenas linhas acima dela |
