# Glossário

Termos técnicos usados no projeto, em ordem alfabética. Atualizado ao final de cada etapa.

| Termo | Definição |
|---|---|
| CLI | *Command-Line Interface*: programa operado por comandos no terminal (aqui: Databricks CLI, Supabase CLI, GitHub CLI) |
| devDependency | Dependência do `package.json` usada apenas no desenvolvimento; instalada com `npm install <pacote> --save-dev` |
| DNS | *Domain Name System*: serviço que traduz o nome de um host em endereço IP |
| Execution Policy | Política do PowerShell que controla a execução de scripts `.ps1`; o padrão `Restricted` bloqueia todos |
| Free Edition | Edição gratuita e sem prazo do Databricks, com compute serverless e limites de uso e de acesso de saída à internet |
| OAuth | Protocolo de autorização em que o login é feito pelo navegador e a CLI recebe um token temporário, sem guardar senha ou token fixo em arquivo |
| OLTP | *Online Transaction Processing*: banco de dados do sistema operacional (vendas, cadastros), otimizado para muitas escritas pequenas. Aqui, o Supabase |
| Pooler (Supabase) | Intermediário de conexões do Postgres no Supabase. Porta 5432: session pooler; porta 6543: transaction pooler |
| Profile (Databricks CLI) | Configuração nomeada de conexão com um workspace, salva em `~/.databrickscfg` |
| Serverless | Compute gerenciado pelo provedor, sem provisionar clusters; na Free Edition roda notebooks e consultas |
| SQL Warehouse | Recurso de compute do Databricks para consultas SQL; na Free Edition apenas o tamanho 2X-Small |
| TCP | *Transmission Control Protocol*: protocolo de conexão confiável sobre o qual o Postgres e o JDBC trafegam |
| uv | Gerenciador de pacotes e de versões do Python; fixa a versão com `uv python pin` e instala dependências com `uv sync` |
