# Vantrello

Snapshots diários do Trello em DuckDB (armazenados no Supabase) e um dashboard para análise de boards/cards/movimentos.

## 🚀 Funcionalidades

- **Extração Segura**: Backup completo de banco PostgreSQL em modo read-only
- **Conversão Inteligente**: Transforma dados JSON em banco DuckDB estruturado
- **Upload Automático**: Envia snapshots para Supabase Storage
- **Metadados**: Preserva informações de schema e timestamp de criação
- **Tratamento de Tipos**: Converte UUID, Decimal, DateTime para formatos compatíveis
- **Sistema de Logs**: Logging completo com upload automático para Supabase Storage

## 📋 Pré-requisitos

- Python 3.9+
- Conta Supabase com Storage configurado
- Credenciais de API do Trello (`TRELLO_KEY` e `TRELLO_TOKEN`)

## 🛠️ Instalação

1. Clone o repositório:
```bash
git clone <repository-url>
cd vantrello
```

2. Instale as dependências:
```bash
pip install -r requirements.txt
```

3. Configure as variáveis de ambiente (crie um arquivo `.env`):
```env
# Supabase
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_KEY=your-anon-key
SUPABASE_BUCKET=vantrello
SUPABASE_PREFIX=snapshots/

SNAPSHOTS_DIR=snapshots

# Trello API
TRELLO_KEY=your-trello-key
TRELLO_TOKEN=your-trello-token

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
1. Coletar dados dos boards do Trello (usuário do token)
2. Criar um banco DuckDB com timestamp único (microssegundos)
3. Fazer upload do snapshot para o Supabase Storage
4. Gerar logs detalhados de todo o processo (com upload opcional)

## 📁 Estrutura do Projeto

```
vantrello/
├── src/
│   ├── main.py          # Ponto de entrada principal
│   ├── orchestrator.py  # Coordena o fluxo de execução
│   ├── trello_builder.py# Constrói DuckDB direto da API do Trello
│   ├── uploader.py      # Upload para Supabase
│   ├── logger.py        # Sistema de logging com upload
│   └── config.py        # Configurações e variáveis de ambiente
├── requirements.txt     # Dependências Python
└── README.md           # Este arquivo
```

## 🔧 Componentes

### TrelloDuckBuilder (snapshot direto da API)
- Conecta na API do Trello (`TRELLO_KEY`/`TRELLO_TOKEN`)
- Gera `.duckdb` direto (sem JSON intermediário) e envia ao Supabase

### Uploader
- Faz upload do arquivo DuckDB para Supabase Storage
- Usa bucket e prefixo configuráveis
- Permite sobrescrever arquivos existentes

### Orchestrator
- Coordena TrelloDuckBuilder + upload p/ Supabase
- Retorna caminhos local e remoto do snapshot

### Logger

### Logger
- Sistema de logging com upload opcional para `logs/` no Supabase.

### Schema do snapshot (tabelas geradas)
- `trello_boards(id, name, closed, dateLastActivity, url, shortLink)`
- `trello_lists(id, boardId, name, pos, closed)`
- `trello_cards(id, boardId, listId, name, description, closed, due, start, dateLastActivity, url, shortLink)`
- `trello_members(id, username, fullName)`
- `trello_card_members(cardId, memberId)`
- `trello_actions(id, boardId, cardId, actionType, memberCreatorId, date, data_json)`
- `snapshot_meta(key, value)`

Observação: `memberCreatorId` indica quem executou cada ação (criou/moveu/revisou/finalizou). Essa coluna é usada no dashboard para mostrar os nomes dos autores.

## 🔒 Segurança

O sistema é **100% seguro** para execução em produção:

- ✅ Conexão PostgreSQL em modo read-only
- ✅ Apenas comandos SELECT executados
- ✅ Nenhuma operação de modificação de dados
- ✅ Não pode truncar ou alterar tabelas
- ✅ Apenas extração de dados existentes

## 📊 Dashboard

- Lê snapshots `.duckdb` do Supabase (`SUPABASE_BUCKET`/`SUPABASE_PREFIX`).
- “Gerar novo snapshot agora”: cria e envia um snapshot do Trello sem sair do dashboard.
- Seleção de board: direta pelo nome (não exige tokens Txx/Gxx).
- KPIs: cards totais, em Done/Review (no momento), abertos.
- Métricas de tempo (em dias úteis): Lead, Cycle, Review.
- Tabela detalhada com autores (quem criou/moveu/revisou/finalizou).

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
