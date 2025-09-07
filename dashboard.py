# app.py
# pip install streamlit supabase duckdb pandas python-dateutil

import os
import io
import re
import duckdb
import pandas as pd
import streamlit as st
from dateutil import tz
from datetime import datetime, timedelta
from supabase import create_client
from src.trello_builder import TrelloDuckBuilder
from src.uploader import Uploader
from dotenv import load_dotenv

# Carregar variáveis do .env
load_dotenv()

# ==== CONFIG SUPABASE ====
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
BUCKET = os.getenv("SUPABASE_BUCKET", "vantrello")
PREFIX = os.getenv("SUPABASE_PREFIX", "snapshots/")
SNAPSHOTS_DIR = os.getenv("SNAPSHOTS_DIR", "snapshots")

# (Para o construtor de snapshots) Trello API creds via .env
TRELLO_KEY = os.getenv("TRELLO_KEY")
TRELLO_TOKEN = os.getenv("TRELLO_TOKEN")

# ==== FUNÇÕES AUX ====
SIZE_TAGS = ["SIZE_PP", "SIZE_P", "SIZE_M", "SIZE_G", "SIZE_GG"]
SIZE_MIN = {"SIZE_PP": 15, "SIZE_P": 30, "SIZE_M": 60, "SIZE_G": 120, "SIZE_GG": 240}

def list_snapshots(sb):
    files = sb.storage.from_(BUCKET).list(path=PREFIX)
    snaps = sorted([f["name"] for f in files if f["name"].endswith(".duckdb")])
    return snaps

def download_snapshot(sb, name):
    data = sb.storage.from_(BUCKET).download(PREFIX + name)
    local_path = f"/tmp/{name}"
    with open(local_path, "wb") as f:
        f.write(data)
    return local_path

def sunday_before(dt):
    # domingo anterior à data dt (início da sprint)
    d = dt - timedelta(days=1)
    return d - timedelta(days=(d.weekday()+1) % 7)  # weekday: Mon=0..Sun=6

def business_days(start, end):
    # dias úteis inclusivos entre start e end
    days = pd.bdate_range(start=start.date(), end=end.date())
    return len(days)

def detect_size(row_text):
    for tag in SIZE_TAGS:
        if tag in row_text:
            return tag
    return None

def has_dod(text):
    if not isinstance(text, str): return False
    return bool(re.search(r"\bDOD\b|Definition of Done", text, re.IGNORECASE))

# ==== DUCKDB JSON/SCHEMA COMPAT LAYER ====
def _get_columns(con, full_table_name: str):
    """Return list of column names for a given table name like 'public.Table' or 'public."Name"'."""
    try:
        rows = con.execute(f"PRAGMA table_info('{full_table_name}')").fetchall()
        return [r[1] for r in rows]  # column name at index 1
    except Exception:
        return []

def _create_or_replace_view(con, view_name: str, select_sql: str):
    con.execute(f"CREATE OR REPLACE TEMP VIEW {view_name} AS {select_sql}")

def _sql_literal(val):
    if val is None:
        return "NULL"
    if isinstance(val, str):
        return "'" + val.replace("'", "''") + "'"
    if isinstance(val, (int, float)):
        return str(val)
    # Fallback to string
    s = str(val)
    return "'" + s.replace("'", "''") + "'"

def _ensure_views(con):
    """Create temp views over public tables.
    If the snapshot stores rows as a single JSON column ('json'),
    extract needed fields. Otherwise, pass-through SELECT *.
    Creates: v_ModuleSprint, v_Group, v_GroupStudents, v_Task, v_Board, v_Workspace
    """
    tables = {
        'ModuleSprint': 'public.ModuleSprint',
        'Group': 'public."Group"',
        'GroupStudents': 'public."_GroupStudents"',
        'Task': 'public.Task',
        'Board': 'public.Board',
        'Workspace': 'public.Workspace',
        'TaskAssignment': 'public.TaskAssignment',
        'ListMovement': 'public.ListMovement',
        'Column': 'public.Column',
    }

    # ModuleSprint
    cols = _get_columns(con, tables['ModuleSprint'])
    if 'json' in cols and not {'id', 'number', 'startDate'} <= set(cols):
        _create_or_replace_view(
            con,
            'v_ModuleSprint',
            """
            SELECT
                CAST(json->>'id' AS VARCHAR)              AS id,
                CAST(json->>'moduleId' AS VARCHAR)        AS moduleId,
                CAST(json->>'number' AS INTEGER)          AS number,
                CAST(json->>'startDate' AS TIMESTAMP)     AS startDate,
                CAST(json->>'endDate' AS TIMESTAMP)       AS endDate,
                CAST(json->>'weekCount' AS INTEGER)       AS weekCount
            FROM public.ModuleSprint
            """
        )
    else:
        _create_or_replace_view(con, 'v_ModuleSprint', "SELECT * FROM public.ModuleSprint")

    # Group
    cols = _get_columns(con, tables['Group'])
    if 'json' in cols and not {'id', 'number'} <= set(cols):
        _create_or_replace_view(
            con,
            'v_Group',
            """
            SELECT
                CAST(json->>'id' AS VARCHAR)       AS id,
                CAST(json->>'number' AS INTEGER)   AS number,
                CAST(json->>'turmaId' AS VARCHAR)  AS turmaId
            FROM public."Group"
            """
        )
    else:
        _create_or_replace_view(con, 'v_Group', 'SELECT * FROM public."Group"')

    # _GroupStudents
    cols = _get_columns(con, tables['GroupStudents'])
    if 'json' in cols and not {'A', 'B'} <= set(cols):
        _create_or_replace_view(
            con,
            'v_GroupStudents',
            """
            SELECT
                CAST(json->>'A' AS VARCHAR) AS "A",
                CAST(json->>'B' AS VARCHAR) AS "B"
            FROM public."_GroupStudents"
            """
        )
    else:
        _create_or_replace_view(con, 'v_GroupStudents', 'SELECT * FROM public."_GroupStudents"')

    # Task
    cols = _get_columns(con, tables['Task'])
    if 'json' in cols and 'id' not in cols:
        _create_or_replace_view(
            con,
            'v_Task',
            """
            SELECT
                CAST(json->>'id' AS VARCHAR)            AS id,
                CAST(json->>'boardId' AS VARCHAR)       AS boardId,
                CAST(json->>'title' AS VARCHAR)         AS title,
                CAST(json->>'description' AS VARCHAR)   AS description,
                CAST(json->>'createdAt' AS TIMESTAMP)   AS createdAt,
                CAST(json->>'startedAt' AS TIMESTAMP)   AS startedAt,
                CAST(json->>'finishedAt' AS TIMESTAMP)  AS finishedAt,
                CAST(json->>'updatedAt' AS TIMESTAMP)   AS updatedAt,
                CAST(json->>'createdById' AS VARCHAR)   AS createdById,
                CAST(json->>'assignedToId' AS VARCHAR)  AS assignedToId,
                CAST(json->>'status' AS VARCHAR)        AS status
            FROM public.Task
            """
        )
    else:
        _create_or_replace_view(con, 'v_Task', 'SELECT * FROM public.Task')

    # Board
    cols = _get_columns(con, tables['Board'])
    if 'json' in cols and 'id' not in cols:
        _create_or_replace_view(
            con,
            'v_Board',
            """
            SELECT
                CAST(json->>'id' AS VARCHAR)          AS id,
                CAST(json->>'sprint' AS INTEGER)      AS sprint,
                CAST(json->>'workspaceId' AS VARCHAR) AS workspaceId,
                CAST(json->>'createdAt' AS TIMESTAMP) AS createdAt
            FROM public.Board
            """
        )
    else:
        _create_or_replace_view(con, 'v_Board', 'SELECT * FROM public.Board')

    # Workspace
    cols = _get_columns(con, tables['Workspace'])
    if 'json' in cols and 'id' not in cols:
        _create_or_replace_view(
            con,
            'v_Workspace',
            """
            SELECT
                CAST(json->>'id' AS VARCHAR)        AS id,
                CAST(json->>'trelloId' AS VARCHAR)  AS trelloId,
                CAST(json->>'name' AS VARCHAR)      AS name,
                CAST(json->>'groupId' AS VARCHAR)   AS groupId
            FROM public.Workspace
            """
        )
    else:
        _create_or_replace_view(con, 'v_Workspace', 'SELECT * FROM public.Workspace')

    # GitHubRepository
    try:
        cols = _get_columns(con, 'public.GitHubRepository')
        if 'json' in cols and 'id' not in cols:
            _create_or_replace_view(
                con,
                'v_GitHubRepository',
                """
                SELECT
                    CAST(json->>'id' AS VARCHAR)   AS id,
                    CAST(json->>'name' AS VARCHAR) AS name,
                    CAST(json->>'url' AS VARCHAR)  AS url,
                    CAST(json->>'visibility' AS VARCHAR) AS visibility,
                    CAST(json->>'createdAt' AS TIMESTAMP) AS createdAt,
                    CAST(json->>'updatedAt' AS TIMESTAMP) AS updatedAt
                FROM public.GitHubRepository
                """
            )
        else:
            _create_or_replace_view(con, 'v_GitHubRepository', 'SELECT * FROM public.GitHubRepository')
    except Exception:
        pass

    # TaskAssignment
    cols = _get_columns(con, tables['TaskAssignment'])
    if 'json' in cols and 'taskId' not in cols:
        _create_or_replace_view(
            con,
            'v_TaskAssignment',
            """
            SELECT
                CAST(json->>'id' AS VARCHAR)      AS id,
                CAST(json->>'taskId' AS VARCHAR)  AS taskId,
                CAST(json->>'userId' AS VARCHAR)  AS userId,
                CAST(json->>'assignedAt' AS TIMESTAMP) AS assignedAt
            FROM public.TaskAssignment
            """
        )
    else:
        _create_or_replace_view(con, 'v_TaskAssignment', 'SELECT * FROM public.TaskAssignment')

    # ListMovement
    cols = _get_columns(con, tables['ListMovement'])
    if 'json' in cols and 'id' not in cols:
        _create_or_replace_view(
            con,
            'v_ListMovement',
            """
            SELECT
                CAST(json->>'id' AS VARCHAR)          AS id,
                CAST(json->>'taskId' AS VARCHAR)      AS taskId,
                CAST(json->>'timestamp' AS TIMESTAMP) AS timestamp,
                CAST(json->>'assigneeId' AS VARCHAR)  AS assigneeId,
                CAST(json->>'fromColumnId' AS VARCHAR) AS fromColumnId,
                CAST(json->>'movedById' AS VARCHAR)   AS movedById,
                CAST(json->>'toColumnId' AS VARCHAR)  AS toColumnId
            FROM public.ListMovement
            """
        )
    else:
        _create_or_replace_view(con, 'v_ListMovement', 'SELECT * FROM public.ListMovement')

    # Column
    cols = _get_columns(con, tables['Column'])
    if 'json' in cols and 'id' not in cols:
        _create_or_replace_view(
            con,
            'v_Column',
            """
            SELECT
                CAST(json->>'id' AS VARCHAR)        AS id,
                CAST(json->>'name' AS VARCHAR)      AS name,
                CAST(json->>'position' AS INTEGER)  AS position,
                CAST(json->>'activityStatus' AS VARCHAR) AS activityStatus,
                CAST(json->>'wipLimit' AS INTEGER)  AS wipLimit,
                CAST(json->>'boardId' AS VARCHAR)   AS boardId
            FROM public.Column
            """
        )
    else:
        _create_or_replace_view(con, 'v_Column', 'SELECT * FROM public.Column')

# ==== DATETIME PARSING HELPERS ====
def _to_dt(values):
    """Parse ISO-8601 datetimes resiliently (with/without fractional seconds)."""
    try:
        return pd.to_datetime(values, errors='coerce', format='ISO8601')
    except Exception:
        # Fallback to mixed inference if pandas version requires
        try:
            return pd.to_datetime(values, errors='coerce', format='mixed')
        except Exception:
            return pd.to_datetime(values, errors='coerce')

def parse_repo_tokens(name: str):
    """Extrai tokens (year-semester-tri, Txx, Gxx) de nomes de repositório/Workspace.
    Retorna (period, Txx, Gxx) quando encontrados, caso contrário None para ausentes.
    """
    if not isinstance(name, str):
        return None, None, None
    period = None
    m_period = re.search(r"\b(\d{4}-\d[A-Z])\b", name)
    if m_period:
        period = m_period.group(1)
    m_t = re.search(r"\bT(\d{2})\b", name)
    t = f"T{m_t.group(1)}" if m_t else None
    m_g = re.search(r"\bG(\d{2})\b", name)
    g = f"G{m_g.group(1)}" if m_g else None
    return period, t, g

def calculate_cycle_time(con, group_id, sprint_number):
    """Cycle Time: tempo entre início de trabalho e conclusão.
    Usa startedAt se existir; caso contrário, createdAt. Considera concluída quando finishedAt não é nulo.
    """
    try:
        query = """
        SELECT
            t.id,
            t.title,
            COALESCE(t.startedAt, t.createdAt) AS start_time,
            t.finishedAt AS end_time
        FROM v_Task t
        JOIN v_Board b ON t.boardId = b.id
        JOIN v_Workspace w ON b.workspaceId = w.id
        WHERE w.groupId = ?
          AND b.sprint = ?
          AND t.finishedAt IS NOT NULL
          AND COALESCE(t.startedAt, t.createdAt) IS NOT NULL
        """
        df = con.execute(query, [group_id, sprint_number]).fetch_df()
        if df.empty:
            return None, 0
        df['start_time'] = _to_dt(df['start_time'])
        df['end_time'] = _to_dt(df['end_time'])
        df = df.dropna(subset=['start_time', 'end_time'])
        if df.empty:
            return None, 0
        df['cycle_time_days'] = df.apply(lambda row: business_days(row['start_time'], row['end_time']), axis=1)
        return df['cycle_time_days'].mean(), len(df)
    except Exception as e:
        st.error(f"Erro ao calcular Cycle Time: {e}")
        return None, 0

def calculate_lead_time(con, group_id, sprint_number):
    """Lead Time: tempo entre createdAt e finishedAt (conclusão)."""
    try:
        query = """
        SELECT
            t.id,
            t.title,
            t.createdAt AS start_time,
            t.finishedAt AS end_time
        FROM v_Task t
        JOIN v_Board b ON t.boardId = b.id
        JOIN v_Workspace w ON b.workspaceId = w.id
        WHERE w.groupId = ?
          AND b.sprint = ?
          AND t.createdAt IS NOT NULL
          AND t.finishedAt IS NOT NULL
        """
        df = con.execute(query, [group_id, sprint_number]).fetch_df()
        if df.empty:
            return None, 0
        df['start_time'] = _to_dt(df['start_time'])
        df['end_time'] = _to_dt(df['end_time'])
        df = df.dropna(subset=['start_time', 'end_time'])
        if df.empty:
            return None, 0
        df['lead_time_days'] = df.apply(lambda row: business_days(row['start_time'], row['end_time']), axis=1)
        return df['lead_time_days'].mean(), len(df)
    except Exception as e:
        st.error(f"Erro ao calcular Lead Time: {e}")
        return None, 0

def calculate_review_time(con, group_id, sprint_number):
    """Tempo médio entre entrada em coluna 'review' e finishedAt.
    Derivado de ListMovement + Column; ignora tasks sem finishedAt ou sem passagem por review.
    """
    try:
        query = """
        WITH review_entries AS (
            SELECT lm.taskId,
                   MIN(lm.timestamp) AS entered_review_at
            FROM v_ListMovement lm
            JOIN v_Column c ON lm.toColumnId = c.id
            JOIN v_Task t ON t.id = lm.taskId
            JOIN v_Board b ON t.boardId = b.id
            JOIN v_Workspace w ON b.workspaceId = w.id
            WHERE w.groupId = ?
              AND b.sprint = ?
              AND c.name ILIKE '%review%'
            GROUP BY lm.taskId
        )
        SELECT t.id,
               re.entered_review_at AS start_time,
               t.finishedAt        AS end_time
        FROM review_entries re
        JOIN v_Task t ON t.id = re.taskId
        WHERE t.finishedAt IS NOT NULL
        """
        # Criar views auxiliares se ainda não existirem
        _create_or_replace_view(con, 'v_ListMovement', 'SELECT * FROM public.ListMovement')
        _create_or_replace_view(con, 'v_Column', 'SELECT * FROM public.Column')

        df = con.execute(query, [group_id, sprint_number]).fetch_df()
        if df.empty:
            return None, 0
        df['start_time'] = _to_dt(df['start_time'])
        df['end_time'] = _to_dt(df['end_time'])
        df = df.dropna(subset=['start_time', 'end_time'])
        if df.empty:
            return None, 0
        df['review_time_days'] = df.apply(lambda row: business_days(row['start_time'], row['end_time']), axis=1)
        return df['review_time_days'].mean(), len(df)
    except Exception as e:
        st.error(f"Erro ao calcular tempo de review: {e}")
        return None, 0

def calculate_individual_metrics(con, group_id, sprint_number):
    """Calcula métricas individuais (Fator A, B, C) para cada estudante do grupo"""
    try:
        # Buscar estudantes do grupo
        students_query = """
        SELECT DISTINCT gs."B" as studentId
        FROM v_GroupStudents gs
        WHERE gs."A" = ?
        """
        students_df = con.execute(students_query, [group_id]).fetch_df()

        if students_df.empty:
            return pd.DataFrame()

        individual_metrics = []

        for _, student_row in students_df.iterrows():
            student_id = student_row['studentId']

            # Buscar tasks do estudante na sprint
            tasks_query = """
            SELECT DISTINCT
                t.id,
                t.title,
                t.createdAt,
                t.finishedAt,
                t.createdById
            FROM v_Task t
            JOIN v_Board b ON t.boardId = b.id
            JOIN v_Workspace w ON b.workspaceId = w.id
            LEFT JOIN v_TaskAssignment ta ON ta.taskId = t.id AND ta.userId = ?
            WHERE w.groupId = ?
              AND b.sprint = ?
              AND (t.createdById = ? OR ta.userId IS NOT NULL)
            """

            student_tasks = con.execute(tasks_query, [student_id, group_id, sprint_number, student_id]).fetch_df()

            if student_tasks.empty:
                continue

            # Calcular métricas
            student_tasks['createdAt'] = _to_dt(student_tasks['createdAt'])
            student_tasks['finishedAt'] = _to_dt(student_tasks['finishedAt'])

            # Fator A: Tasks criadas
            fator_a = len(student_tasks[student_tasks['createdById'] == student_id])

            # Fator B: Tasks completadas
            fator_b = len(student_tasks[student_tasks['finishedAt'].notna()])

            # Fator C: Tempo médio de conclusão (em dias úteis)
            completed_tasks = student_tasks[student_tasks['finishedAt'].notna()]
            if not completed_tasks.empty:
                completed_tasks['completion_time'] = completed_tasks.apply(
                    lambda row: business_days(row['createdAt'], row['finishedAt']), axis=1
                )
                fator_c = completed_tasks['completion_time'].mean()
            else:
                fator_c = 0

            individual_metrics.append({
                'studentId': student_id,
                'fator_a': fator_a,
                'fator_b': fator_b,
                'fator_c': fator_c,
                'total_tasks': len(student_tasks)
            })

        return pd.DataFrame(individual_metrics)

    except Exception as e:
        st.error(f"Erro ao calcular métricas individuais: {e}")
        return pd.DataFrame()

def calculate_adjusted_factors(df_individual):
    """Calcula fatores ajustados com regras específicas do Inteli"""
    if df_individual.empty:
        return df_individual

    df = df_individual.copy()

    # Regras de ajuste (exemplo - você pode ajustar conforme necessário)
    # Fator A ajustado: penaliza se criou muitas tasks mas completou poucas
    df['fator_a_ajustado'] = df['fator_a'] * (df['fator_b'] / (df['fator_a'] + 1))

    # Fator B ajustado: bonifica se completou bem as tasks que criou
    df['fator_b_ajustado'] = df['fator_b'] * (df['fator_b'] / (df['fator_a'] + 1))

    # Fator C ajustado: penaliza se demorou muito para completar
    df['fator_c_ajustado'] = df['fator_c'] * (1 / (df['fator_c'] + 1))

    return df

def calculate_ids(df_adjusted):
    """Calcula o IDS (Índice de Desempenho do Sprint)"""
    if df_adjusted.empty:
        return df_adjusted

    df = df_adjusted.copy()

    # Normalizar fatores (0-1)
    for col in ['fator_a_ajustado', 'fator_b_ajustado', 'fator_c_ajustado']:
        if df[col].max() > 0:
            df[f'{col}_normalizado'] = df[col] / df[col].max()
        else:
            df[f'{col}_normalizado'] = 0

    # Calcular IDS (média ponderada dos fatores normalizados)
    # Pesos: A=0.3, B=0.5, C=0.2 (você pode ajustar)
    df['ids'] = (
        df['fator_a_ajustado_normalizado'] * 0.3 +
        df['fator_b_ajustado_normalizado'] * 0.5 +
        df['fator_c_ajustado_normalizado'] * 0.2
    )

    return df

# ==== APP ====
st.set_page_config(page_title="Sprint Analytics Dashboard", layout="wide")
st.title("🚀 Sprint Analytics Dashboard • Inteli")
st.caption("Lendo snapshots .duckdb do Supabase; fonte dos snapshots: Trello")

# Conectar Supabase e selecionar snapshot
if not SUPABASE_URL or not SUPABASE_KEY:
    st.error("SUPABASE_URL e SUPABASE_KEY não definidos. Configure no .env.")
    st.stop()
sb = create_client(SUPABASE_URL, SUPABASE_KEY)

# Ações de snapshot
st.subheader("Snapshots do Trello")
if st.button("Gerar novo snapshot agora", type="primary"):
    if not TRELLO_KEY or not TRELLO_TOKEN:
        st.error("TRELLO_KEY/TRELLO_TOKEN não definidos no .env.")
        st.stop()
    with st.spinner("Gerando snapshot a partir do Trello e enviando para o Supabase... isso pode levar alguns minutos"):
        builder = TrelloDuckBuilder(TRELLO_KEY, TRELLO_TOKEN, SNAPSHOTS_DIR)
        duck_path = builder.build()
        uploader = Uploader(SUPABASE_URL, SUPABASE_KEY, BUCKET, PREFIX)
        remote = uploader.upload_file(duck_path)
    st.success(f"Snapshot gerado e enviado: {remote}")
    st.experimental_rerun()
snaps = list_snapshots(sb)
if not snaps:
    st.error("Nenhum snapshot .duckdb encontrado em vantrello/snapshots/.")
    st.stop()
snap_name = st.selectbox("Selecione o snapshot (.duckdb):", snaps, index=len(snaps)-1)
local_duck = download_snapshot(sb, snap_name)
st.caption(f"Usando snapshot: {snap_name}")

# Abrir DuckDB
con = duckdb.connect(local_duck, read_only=True)

# Se o snapshot for de Trello, usar o schema trello_*; caso contrário, manter compat.
has_trello = False
try:
    has_trello = bool(con.execute("""
        SELECT COUNT(*)>0 FROM information_schema.tables WHERE table_name='trello_boards'
    """).fetchone()[0])
except Exception:
    has_trello = False

if has_trello:
    # ==== Modo Trello Snapshot ====
    st.subheader("Snapshot Trello detectado")
    df_boards = con.execute("SELECT id, name, closed, dateLastActivity, shortLink FROM trello_boards").fetch_df()
    if df_boards.empty:
        st.error("Snapshot Trello sem boards.")
        st.stop()

    # Seleção direta de board (novo schema não exige tokens)
    df_boards = df_boards.sort_values(['closed','dateLastActivity','name'], ascending=[True, False, True]).reset_index(drop=True)
    df_boards['label'] = df_boards.apply(lambda r: f"{r['name']}{' (closed)' if r['closed'] else ''} — {(r['shortLink'] if pd.notna(r['shortLink']) else str(r['id'])[:8])}", axis=1)
    board_label = st.selectbox("Board:", df_boards['label'].tolist())
    sel_board = df_boards[df_boards['label'] == board_label].iloc[0]
    board_id = sel_board['id']

    # Classificar listas por papel
    con.execute("DROP VIEW IF EXISTS v_list_roles")
    _bid = _sql_literal(board_id)
    con.execute(
        f"""
        CREATE TEMP VIEW v_list_roles AS
        SELECT l.*, CASE
            WHEN lower(name) LIKE '%review%' OR lower(name) LIKE '%revis%' THEN 'review'
            WHEN lower(name) LIKE '%done%' OR lower(name) LIKE '%conclu%' OR lower(name) LIKE '%pronto%' OR lower(name) LIKE '%finaliz%' THEN 'done'
            WHEN lower(name) LIKE '%doing%' OR lower(name) LIKE '%in progress%' OR lower(name) LIKE '%andamento%' OR lower(name) LIKE '%wip%' OR lower(name) LIKE '%dev%' THEN 'in_progress'
            WHEN lower(name) LIKE '%backlog%' OR lower(name) LIKE '%to do%' OR lower(name) LIKE '%todo%' OR lower(name) LIKE '%a fazer%' THEN 'backlog'
            ELSE 'other'
        END AS role
        FROM trello_lists l
        WHERE l.boardId = {_bid}
        """
    )

    # Movimentos de listas (toList)
    con.execute("DROP VIEW IF EXISTS v_movements")
    # Detectar se existe coluna memberCreatorId
    try:
        has_mcid = 'memberCreatorId' in [r[1] for r in con.execute("PRAGMA table_info('trello_actions')").fetchall()]
    except Exception:
        has_mcid = False
    if not has_mcid:
        st.warning("Este snapshot não contém o autor das ações (memberCreatorId). Gere um novo snapshot para ver os nomes de quem criou/moveu/revisou.")
    select_mcid = "a.memberCreatorId" if has_mcid else "CAST(NULL AS TEXT)"
    con.execute(
        f"""
        CREATE TEMP VIEW v_movements AS
        SELECT a.cardId,
               CAST(a.date AS TIMESTAMP) AS ts,
               json_extract_string(a.data_json, '$.listAfter.id') AS toListId,
               {select_mcid} AS memberCreatorId
        FROM trello_actions a
        WHERE a.boardId = {_bid}
          AND a.cardId IS NOT NULL
          AND a.actionType = 'updateCard'
          AND json_extract_string(a.data_json, '$.listAfter.id') IS NOT NULL
        """
    )

    # Criadas
    # Criadas (com autor)
    con.execute("DROP VIEW IF EXISTS v_created")
    con.execute(
        f"""
        CREATE TEMP VIEW v_created AS
        WITH base AS (
            SELECT cardId, CAST(date AS TIMESTAMP) AS ts, {select_mcid} AS memberCreatorId
            FROM trello_actions
            WHERE boardId = {_bid} AND cardId IS NOT NULL AND actionType IN ('createCard','copyCard','moveCardToBoard')
        ), mins AS (
            SELECT cardId, MIN(ts) AS ts FROM base GROUP BY cardId
        )
        SELECT b.cardId, b.ts AS created_at, b.memberCreatorId AS created_by
        FROM base b JOIN mins m ON b.cardId = m.cardId AND b.ts = m.ts
        """
    )
    df_created = con.execute("SELECT * FROM v_created").fetch_df()

    # Primeira entrada por papel
    def first_entry(role, col_ts_name, col_user_name):
        con.execute("DROP VIEW IF EXISTS v_first")
        con.execute(
            f"""
            CREATE TEMP VIEW v_first AS
            WITH filt AS (
                SELECT m.cardId, m.ts, m.memberCreatorId
                FROM v_movements m
                JOIN v_list_roles lr ON lr.id = m.toListId
                WHERE lr.role = '{role}'
            ), mins AS (
                SELECT cardId, MIN(ts) AS ts FROM filt GROUP BY cardId
            )
            SELECT f.cardId, f.ts AS {col_ts_name}, f.memberCreatorId AS {col_user_name}
            FROM filt f JOIN mins m ON f.cardId = m.cardId AND f.ts = m.ts
            """
        )
        return con.execute(f"SELECT * FROM v_first").fetch_df()

    df_start = first_entry('in_progress', 'started_at', 'started_by')
    df_review = first_entry('review', 'review_at', 'review_by')
    df_finish = first_entry('done', 'finished_at', 'finished_by')

    # Cards do board
    df_cards = con.execute("SELECT id, name, listId, closed, dateLastActivity FROM trello_cards WHERE boardId=?", [board_id]).fetch_df()

    # Montar dataset de tempos
    tempo = df_cards[['id','name']].merge(df_created, left_on='id', right_on='cardId', how='left').drop(columns=['cardId'])
    tempo = tempo.merge(df_start, left_on='id', right_on='cardId', how='left').drop(columns=['cardId'])
    tempo = tempo.merge(df_review, left_on='id', right_on='cardId', how='left').drop(columns=['cardId'])
    tempo = tempo.merge(df_finish, left_on='id', right_on='cardId', how='left').drop(columns=['cardId'])

    # KPIs
    lists_df = con.execute("SELECT id, name, role FROM v_list_roles").fetch_df()
    done_ids = set(lists_df[lists_df['role']=='done']['id'].tolist())
    review_ids = set(lists_df[lists_df['role']=='review']['id'].tolist())

    total_cards = len(df_cards)
    cards_done_now = len(df_cards[df_cards['listId'].isin(done_ids)]) if done_ids else 0
    cards_review_now = len(df_cards[df_cards['listId'].isin(review_ids)]) if review_ids else 0
    cards_open = len(df_cards[~df_cards['closed']]) if 'closed' in df_cards else total_cards

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Cards totais", total_cards)
    c2.metric("Em Done (agora)", cards_done_now)
    c3.metric("Em Review (agora)", cards_review_now)
    c4.metric("Abertos", cards_open)

    # Métricas de tempo
    def _safe_days(d1, d2):
        if pd.isna(d1) or pd.isna(d2):
            return None
        return business_days(pd.to_datetime(d1), pd.to_datetime(d2))

    tempo['lead_days'] = tempo.apply(lambda r: _safe_days(r.get('created_at'), r.get('finished_at')), axis=1)
    tempo['cycle_days'] = tempo.apply(lambda r: _safe_days(r.get('started_at'), r.get('finished_at')), axis=1)
    tempo['review_days'] = tempo.apply(lambda r: _safe_days(r.get('review_at'), r.get('finished_at')), axis=1)

    lead_vals = tempo['lead_days'].dropna()
    cycle_vals = tempo['cycle_days'].dropna()
    review_vals = tempo['review_days'].dropna()

    col1, col2, col3 = st.columns(3)
    col1.metric("Lead Time médio", f"{lead_vals.mean():.1f} dias úteis" if not lead_vals.empty else "N/A", f"{lead_vals.size} cards")
    col2.metric("Cycle Time médio", f"{cycle_vals.mean():.1f} dias úteis" if not cycle_vals.empty else "N/A", f"{cycle_vals.size} cards")
    col3.metric("Tempo de Review", f"{review_vals.mean():.1f} dias úteis" if not review_vals.empty else "N/A", f"{review_vals.size} cards")

    # Métricas por membro (baseadas em atribuições)
    df_assign = con.execute("SELECT cardId, memberId FROM trello_card_members").fetch_df()
    card_times = tempo[['id','created_at','finished_at','lead_days','cycle_days']].rename(columns={'id':'cardId'})
    per_member = df_assign.merge(card_times, on='cardId', how='left')
    # Total de cards atribuídos
    fa = per_member.groupby('memberId')['cardId'].count().rename('assigned_total').reset_index()
    # Completados
    fb = per_member[per_member['finished_at'].notna()].groupby('memberId')['cardId'].count().rename('completed').reset_index()
    # Lead médio
    fc = per_member[per_member['finished_at'].notna()].groupby('memberId')['lead_days'].mean().rename('lead_avg_days').reset_index()
    df_individual = fa.merge(fb, on='memberId', how='left').merge(fc, on='memberId', how='left').fillna(0)

    if not df_individual.empty:
        st.subheader("Métricas Individuais (por membro do Trello)")
        # Mapear nomes
        df_members = con.execute("SELECT id, username, fullName FROM trello_members").fetch_df()
        name_map = {r['id']: (r['fullName'] or r['username'] or r['id']) for _, r in df_members.iterrows()}
        df_individual['member'] = df_individual['memberId'].map(name_map)
        st.dataframe(df_individual[['member','assigned_total','completed','lead_avg_days']].sort_values('completed', ascending=False), use_container_width=True)

    # Tabela de cards com marcos e autores
    st.subheader("Cards e marcos de tempo")
    # Mapear nomes
    df_members = con.execute("SELECT id, username, fullName FROM trello_members").fetch_df()
    name_map = {r['id']: (r['fullName'] or r['username'] or r['id']) for _, r in df_members.iterrows()}
    tempo['created_by_name'] = tempo['created_by'].map(name_map)
    tempo['started_by_name'] = tempo['started_by'].map(name_map)
    tempo['review_by_name'] = tempo['review_by'].map(name_map)
    tempo['finished_by_name'] = tempo['finished_by'].map(name_map)
    show = tempo[['name','created_at','created_by_name','started_at','started_by_name','review_at','review_by_name','finished_at','finished_by_name','lead_days','cycle_days','review_days']].copy()
    st.dataframe(show.sort_values('finished_at', na_position='last'), use_container_width=True)
    if has_trello and not has_mcid:
        st.caption("Dica: clique em 'Gerar novo snapshot agora' no topo para capturar os autores das ações.")

    st.stop()

# ==== Compatibilidade com snapshots antigos (Postgres) ====
_ensure_views(con)

# Carregar tabelas necessárias
# public.ModuleSprint: número e datas da sprint
df_ms = con.execute("""
    SELECT id, moduleId, number, startDate, endDate, weekCount
    FROM v_ModuleSprint
""").fetch_df()
# Normalizar tipos de sprint e datas
if not df_ms.empty:
    df_ms['number'] = pd.to_numeric(df_ms['number'], errors='coerce')
    df_ms = df_ms.dropna(subset=['number']).copy()
    df_ms['number'] = df_ms['number'].astype('int64')
    # Garantir datetime consistente
    df_ms['startDate'] = _to_dt(df_ms['startDate'])
    df_ms['endDate'] = _to_dt(df_ms['endDate'])

# public.Group
df_group = con.execute("""
    SELECT id, number, turmaId
    FROM v_Group
""").fetch_df()

# public._GroupStudents (A=groupId, B=studentId)
df_gs = con.execute('SELECT "A" AS groupId, "B" AS studentId FROM v_GroupStudents').fetch_df()

# public.Task e public.Board (Task.boardId -> Board.id -> sprint)
df_task = con.execute("""
    SELECT t.id, t.boardId, t.title, t.description, t.createdAt, t.createdById
    FROM v_Task t
""").fetch_df()

df_board = con.execute("""
    SELECT id, sprint, workspaceId, createdAt
    FROM v_Board
""").fetch_df()

# Garantir parsing de datas do Board
if not df_board.empty and 'createdAt' in df_board.columns:
    df_board['createdAt'] = _to_dt(df_board['createdAt'])

# public.Workspace (groupId)
df_ws = con.execute("""
    SELECT id, trelloId, name, groupId
    FROM v_Workspace
""").fetch_df()

# Join para achar o groupId de cada task
df_tb = df_task.merge(df_board, left_on="boardId", right_on="id", how="left", suffixes=("", "_board"))
df_tb = df_tb.merge(df_ws[["id","groupId"]], left_on="workspaceId", right_on="id", how="left", suffixes=("", "_ws"))
df_tb = df_tb.rename(columns={"groupId":"groupId"})
df_tb["createdAt"] = _to_dt(df_tb["createdAt"])

# Selecionar repositório (fonte para identificar o grupo)
df_repo = con.execute("SELECT id, name, url FROM v_GitHubRepository ORDER BY name").fetch_df()
if df_repo.empty:
    st.error("Nenhum repositório encontrado no snapshot para identificar o grupo.")
    st.stop()
repo_label = st.selectbox("Repositório (nome):", df_repo['name'].tolist())
sel_repo = df_repo[df_repo['name'] == repo_label].iloc[0]
period, tok_t, tok_g = parse_repo_tokens(sel_repo['name'])
if not (tok_t and tok_g):
    st.error("Não foi possível extrair Txx/Gxx do nome do repositório.")
    st.stop()

# Filtrar possíveis workspaces pelo período e tokens Txx/Gxx
mask = df_ws['name'].astype(str).str.contains(tok_t) & df_ws['name'].astype(str).str.contains(tok_g)
if period:
    mask = mask & df_ws['name'].astype(str).str.contains(period)
ws_candidates = df_ws[mask].copy()
if ws_candidates.empty:
    st.error(f"Nenhum Workspace compatível com {sel_repo['name']} (tokens {period or ''} {tok_t} {tok_g}).")
    st.stop()
if len(ws_candidates) > 1:
    ws_label = st.selectbox(
        "Workspace detectado (múltiplos)",
        ws_candidates['name'].tolist()
    )
    sel_ws = ws_candidates[ws_candidates['name'] == ws_label].iloc[0]
else:
    sel_ws = ws_candidates.iloc[0]

sel_ws_ids = [sel_ws['id']]
sel_group = sel_ws['groupId']
group_num = df_group.loc[df_group['id'] == sel_group, 'number']
group_num = int(group_num.iloc[0]) if not group_num.empty else None
st.caption(f"Grupo detectado: G{group_num or '?'} (workspace {sel_ws['name']})")

# Definir sprints a partir do contexto do workspace
df_board_ws = df_board[df_board['workspaceId'].isin(sel_ws_ids)].copy()

# Fallback local: se ModuleSprint vazio, derivar com base apenas no workspace
df_ms_repo = df_ms.copy()
if df_ms_repo.empty:
    b = df_board_ws.dropna(subset=['sprint', 'createdAt']).copy()
    if not b.empty:
        starts = b.groupby('sprint', as_index=True)['createdAt'].min().sort_values()
        sprints_sorted = list(starts.index)
        df_fin = con.execute(
            """
            SELECT b.sprint, MAX(t.finishedAt) AS max_finished
            FROM v_Task t
            JOIN v_Board b ON t.boardId = b.id
            WHERE t.finishedAt IS NOT NULL AND b.workspaceId = ?
            GROUP BY b.sprint
            """,
            [sel_ws['id']]
        ).fetch_df()
        if not df_fin.empty:
            df_fin['max_finished'] = _to_dt(df_fin['max_finished'])
            fin_map = {int(row['sprint']): row['max_finished'] for _, row in df_fin.iterrows() if pd.notnull(row['max_finished'])}
        else:
            fin_map = {}
        rows = []
        for i, s in enumerate(sprints_sorted):
            start = starts.loc[s]
            next_start = starts.loc[sprints_sorted[i+1]] if i+1 < len(sprints_sorted) else None
            cand_end = fin_map.get(int(s))
            if pd.isna(cand_end) or cand_end is None:
                if pd.notnull(next_start):
                    cand_end = next_start - pd.Timedelta(days=1)
                else:
                    cand_end = start + pd.Timedelta(days=13)
            end = max(cand_end, start)
            rows.append({'id': f'auto_sprint_{int(s)}', 'moduleId': None, 'number': int(s), 'startDate': start, 'endDate': end, 'weekCount': int(round(((end - start).days + 1) / 7)) or 2})
        df_ms_repo = pd.DataFrame(rows)
        df_ms_repo['number'] = pd.to_numeric(df_ms_repo['number'], errors='coerce').astype('Int64').astype('int64')
        df_ms_repo['startDate'] = _to_dt(df_ms_repo['startDate'])
        df_ms_repo['endDate'] = _to_dt(df_ms_repo['endDate'])

sprints = sorted(df_board_ws['sprint'].dropna().unique().tolist())
sel_sprint = st.selectbox("Sprint:", sprints)
try:
    sel_sprint = int(sel_sprint)
except Exception:
    pass

# Datas sprint e domingo anterior
row_ms = df_ms_repo.loc[df_ms_repo["number"] == sel_sprint]
if row_ms.empty:
    st.error(f"Sprint não encontrada. Disponíveis: {sorted(df_board_ws['sprint'].dropna().unique().tolist())}")
    st.stop()

start_dt = _to_dt(row_ms.iloc[0]["startDate"]).to_pydatetime()
end_dt = _to_dt(row_ms.iloc[0]["endDate"]).to_pydatetime()
sun_before = sunday_before(start_dt)

st.write(
    f"Período da Sprint {sel_sprint}: **{start_dt.date()} → {end_dt.date()}** | "
    f"Domingo anterior à planning: **{sun_before.date()}**"
)

# Filtrar tasks do grupo
df_g = df_tb[df_tb["groupId"] == sel_group].copy()

# Filtrar tarefas criadas até o domingo anterior à planning
df_cut = df_g[df_g["createdAt"] <= pd.Timestamp(sun_before, tz=None)].copy()

# Detecção de SIZE por tags no title/description
df_cut["search_blob"] = (df_cut["title"].fillna("") + " " + df_cut["description"].fillna("")).astype(str)
df_cut["size_tag"] = df_cut["search_blob"].apply(detect_size)

# Contagem por SIZE
size_counts = df_cut["size_tag"].value_counts().reindex(SIZE_TAGS, fill_value=0).to_dict()

# Horas planejadas
total_minutes = sum(SIZE_MIN[tag] * size_counts.get(tag, 0) for tag in SIZE_TAGS)
planned_hours = total_minutes / 60.0

# Horas esperadas do grupo: 2h por dia útil * N integrantes * dias úteis da sprint
members = df_gs[df_gs["groupId"] == sel_group]["studentId"].nunique()
days_util = business_days(start_dt, end_dt)
expected_hours = 2 * members * days_util

# KPIs
c1, c2, c3, c4 = st.columns(4)
c1.metric("Tarefas até o domingo", len(df_cut))
c2.metric("Horas planejadas", f"{planned_hours:.1f} h")
c3.metric("Horas esperadas (grupo)", f"{expected_hours:.1f} h")
delta_h = planned_hours - expected_hours
c4.metric("Δ Planejado - Esperado", f"{delta_h:+.1f} h")

# ==== NOVAS MÉTRICAS DE SPRINT ====
st.subheader("📊 Métricas de Performance da Sprint")

# Calcular métricas de tempo
cycle_time, cycle_tasks = calculate_cycle_time(con, sel_group, sel_sprint)
lead_time, lead_tasks = calculate_lead_time(con, sel_group, sel_sprint)
review_time, review_tasks = calculate_review_time(con, sel_group, sel_sprint)

# Métricas de tempo
col1, col2, col3 = st.columns(3)
with col1:
    if cycle_time is not None:
        st.metric("Cycle Time Médio", f"{cycle_time:.1f} dias úteis", f"{cycle_tasks} tasks")
    else:
        st.metric("Cycle Time Médio", "N/A", "0 tasks")

with col2:
    if lead_time is not None:
        st.metric("Lead Time Médio", f"{lead_time:.1f} dias úteis", f"{lead_tasks} tasks")
    else:
        st.metric("Lead Time Médio", "N/A", "0 tasks")

with col3:
    if review_time is not None:
        st.metric("Tempo Médio de Review", f"{review_time:.1f} dias úteis", f"{review_tasks} reviews")
    else:
        st.metric("Tempo Médio de Review", "N/A", "0 reviews")

# Explicação sobre licença poética
st.info("""
**📝 Licença Poética na Fórmula de Mercado**:
As métricas aqui apresentadas são adaptadas para o contexto acadêmico do Inteli,
onde o foco é no aprendizado e desenvolvimento de competências, não apenas na
produtividade pura. Por isso, aplicamos "licença poética" nas fórmulas tradicionais
de mercado para refletir melhor a realidade educacional.
""")

# ==== MÉTRICAS INDIVIDUAIS ====
st.subheader("👥 Métricas Individuais dos Estudantes")

# Calcular métricas individuais
df_individual = calculate_individual_metrics(con, sel_group, sel_sprint)

if not df_individual.empty:
    # Calcular fatores ajustados
    df_adjusted = calculate_adjusted_factors(df_individual)

    # Calcular IDS
    df_ids = calculate_ids(df_adjusted)

    # Mostrar tabela de métricas individuais
    st.write("**Fatores Básicos:**")
    basic_cols = ['studentId', 'fator_a', 'fator_b', 'fator_c', 'total_tasks']
    st.dataframe(df_ids[basic_cols], use_container_width=True)

    st.write("**Fatores Ajustados e IDS:**")
    adjusted_cols = ['studentId', 'fator_a_ajustado', 'fator_b_ajustado', 'fator_c_ajustado', 'ids']
    st.dataframe(df_ids[adjusted_cols], use_container_width=True)

    # Gráfico de IDS
    if 'ids' in df_ids.columns:
        st.bar_chart(df_ids.set_index('studentId')['ids'])

    # Explicação dos fatores
    st.expander("📋 Explicação dos Fatores").write("""
    - **Fator A**: Número de tasks criadas pelo estudante
    - **Fator B**: Número de tasks completadas pelo estudante
    - **Fator C**: Tempo médio de conclusão das tasks (em dias úteis)
    - **Fatores Ajustados**: Versões dos fatores com regras específicas do Inteli
    - **IDS**: Índice de Desempenho do Sprint (0-1, onde 1 é o melhor desempenho)
    """)

else:
    st.warning("Nenhuma métrica individual encontrada para este grupo/sprint.")

# Distribuição por SIZE
st.subheader("Distribuição por SIZE")
dist = pd.DataFrame(
    {"SIZE": SIZE_TAGS,
     "qtd": [size_counts.get(t, 0) for t in SIZE_TAGS],
     "minutos": [SIZE_MIN[t]*size_counts.get(t, 0) for t in SIZE_TAGS]}
)
dist["horas"] = dist["minutos"] / 60.0
st.dataframe(dist, use_container_width=True)

# Tabela de qualidade para leitura diagonal
st.subheader("Tabela de verificação visual (título, descrição, DOD)")
qtable = df_cut[["id","title","description"]].copy()
qtable["has_title"] = qtable["title"].apply(lambda x: bool(isinstance(x, str) and x.strip()))
qtable["has_description"] = qtable["description"].apply(lambda x: bool(isinstance(x, str) and x.strip()))
qtable["has_DOD"] = qtable["description"].apply(has_dod)

# Mostrar colunas mais úteis primeiro
qtable_show = qtable[["id","has_title","has_description","has_DOD","title","description"]]
st.dataframe(qtable_show, use_container_width=True)

st.caption("Regras: SIZE_PP=15m, P=30m, M=60m, G=120m, GG=240m. Dias úteis=seg–sex.")
