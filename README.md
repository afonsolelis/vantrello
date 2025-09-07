# Vantrello

Sistema de backup e migração de dados que extrai dados de PostgreSQL, converte para DuckDB e faz upload para Supabase Storage.

## 🚀 Funcionalidades

- **Extração Segura**: Backup completo de banco PostgreSQL em modo read-only
- **Conversão Inteligente**: Transforma dados JSON em banco DuckDB estruturado
- **Upload Automático**: Envia snapshots para Supabase Storage
- **Metadados**: Preserva informações de schema e timestamp de criação
- **Tratamento de Tipos**: Converte UUID, Decimal, DateTime para formatos compatíveis
- **Sistema de Logs**: Logging completo com upload automático para Supabase Storage

## 📋 Pré-requisitos

- Python 3.7+
- Acesso a banco PostgreSQL
- Conta Supabase com Storage configurado

## 🛠️ Instalação

1. Clone o repositório:
```bash
git clone <repository-url>
cd vantrello
```

2. Instale as dependências:
```bash
pip install -r reqirements.txt
```

3. Configure as variáveis de ambiente (crie um arquivo `.env`):
```env
# PostgreSQL
PG_URI=postgresql://user:password@host:port/database
PG_SCHEMA=public

# Supabase
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=your-anon-key
SUPABASE_BUCKET=vantrello
SUPABASE_PREFIX=snapshots/

# Diretórios (opcional)
OUT_JSON=out_json
SNAPSHOTS_DIR=snapshots

# Configurações de Logging
LOG_LEVEL=INFO
LOG_PREFIX=logs/
ENABLE_LOG_UPLOAD=true
```

## 🎯 Uso

Execute o sistema principal:
```bash
python -m src.main
```

O sistema irá:
1. Conectar ao PostgreSQL e extrair todas as tabelas do schema especificado
2. Gerar arquivos JSON com os dados
3. Criar um banco DuckDB com timestamp único
4. Fazer upload do snapshot para o Supabase Storage
5. Gerar logs detalhados de todo o processo
6. Fazer upload dos logs para a pasta "logs/" no Supabase Storage
7. Exibir os caminhos local e remoto do arquivo

## 📁 Estrutura do Projeto

```
vantrello/
├── src/
│   ├── main.py          # Ponto de entrada principal
│   ├── orchestrator.py  # Coordena o fluxo de execução
│   ├── pg_dumper.py     # Extração de dados PostgreSQL
│   ├── duck_builder.py  # Construção do banco DuckDB
│   ├── uploader.py      # Upload para Supabase
│   ├── logger.py        # Sistema de logging com upload
│   └── config.py        # Configurações e variáveis de ambiente
├── reqirements.txt      # Dependências Python
└── README.md           # Este arquivo
```

## 🔧 Componentes

### (Deprecado) PgDumper/DuckBuilder
- Caminho antigo Postgres→JSON→DuckDB foi removido. O pipeline atual usa apenas Trello→DuckDB.

### Uploader
- Faz upload do arquivo DuckDB para Supabase Storage
- Usa bucket e prefixo configuráveis
- Permite sobrescrever arquivos existentes

### Orchestrator
- Coordena TrelloDuckBuilder + upload p/ Supabase
- Retorna caminhos local e remoto do snapshot

### Logger

### TrelloDuckBuilder (novo)
- Conecta na API do Trello usando `TRELLO_KEY` e `TRELLO_TOKEN` (do .env)
- Cria o DuckDB diretamente (sem arquivos JSON intermediários)
- Coleta todos os boards do usuário do token e fotografa o estado atual:
  - `trello_boards`: id, name, closed, dateLastActivity, url, shortLink
  - `trello_lists`: id, boardId, name, pos, closed
  - `trello_cards`: id, boardId, listId, name, desc, closed, due, start, dateLastActivity, url, shortLink
  - `trello_members`: id, username, fullName
  - `trello_card_members`: cardId, memberId
  - `trello_actions`: id, boardId, cardId, type, date, data_json (movimentações e criação)
- Adiciona metadados em `snapshot_meta` (created_at_unix_us, source)
- Salva o arquivo com nome em microssegundos e envia para o Supabase via `Uploader`

Para habilitar o caminho Trello: defina `USE_TRELLO=true` (padrão) e as variáveis `TRELLO_KEY` e `TRELLO_TOKEN` no `.env`.
- Sistema de logging completo com diferentes níveis (DEBUG, INFO, WARNING, ERROR, CRITICAL)
- Gera logs detalhados de cada etapa do processo
- Upload automático dos logs para Supabase Storage na pasta "logs/"
- Limpeza automática de arquivos de log locais
- Rastreamento de sessões com IDs únicos

## 🔒 Segurança

O sistema é **100% seguro** para execução em produção:

- ✅ Conexão PostgreSQL em modo read-only
- ✅ Apenas comandos SELECT executados
- ✅ Nenhuma operação de modificação de dados
- ✅ Não pode truncar ou alterar tabelas
- ✅ Apenas extração de dados existentes

## 📊 Formato dos Dados

### Arquivos JSON
- Cada tabela gera um arquivo `schema.table.json`
- Dados em formato JSON com encoding UTF-8
- Tratamento automático de tipos especiais

### Manifesto
- Arquivo `_manifest.json` com metadados
- Contém informações sobre tabelas, colunas e contagem de registros

### DuckDB
- Banco com timestamp único no nome
- Tabela `snapshot_meta` com metadados de criação
- Estrutura de schemas preservada do PostgreSQL

## 🚨 Tratamento de Erros

- **Conexão PostgreSQL**: Falha se não conseguir conectar
- **Arquivos JSON**: Cria tabelas vazias se houver erro na importação
- **Upload**: Falha se não conseguir fazer upload para Supabase
- **Tipos de dados**: Converte automaticamente tipos incompatíveis

## 📝 Logs

O sistema possui um sistema de logging completo:

### **Níveis de Log:**
- **DEBUG**: Informações detalhadas para depuração
- **INFO**: Informações gerais do processo
- **WARNING**: Avisos sobre situações não críticas
- **ERROR**: Erros que não impedem a execução
- **CRITICAL**: Erros críticos que interrompem o processo

### **Funcionalidades:**
- Logs detalhados de cada etapa do pipeline
- Upload automático para Supabase Storage na pasta "logs/"
- Arquivos de log com timestamp único
- Limpeza automática de arquivos locais
- Rastreamento de sessões com IDs únicos

### **Saída no Console:**
- Caminho do snapshot local
- Caminho do upload remoto
- Caminho do log enviado para Supabase

## 🔄 Casos de Uso

- **Backup Automatizado**: Criação regular de snapshots
- **Migração de Dados**: Transferência entre diferentes SGBDs
- **Análise de Dados**: Criação de datasets para análise
- **Sincronização**: Backup em nuvem de dados locais
- **Desenvolvimento**: Criação de ambientes de teste

## 🤝 Contribuição

1. Fork o projeto
2. Crie uma branch para sua feature (`git checkout -b feature/AmazingFeature`)
3. Commit suas mudanças (`git commit -m 'Add some AmazingFeature'`)
4. Push para a branch (`git push origin feature/AmazingFeature`)
5. Abra um Pull Request

## 📄 Licença

Este projeto está sob a licença MIT. Veja o arquivo `LICENSE` para mais detalhes.

## 🆘 Suporte

Para suporte, abra uma issue no repositório ou entre em contato com a equipe de desenvolvimento.

---

**Vantrello** - Sistema confiável de backup e migração de dados PostgreSQL → DuckDB → Supabase
