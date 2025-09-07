import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    SUPABASE_URL = os.getenv("SUPABASE_URL")
    SUPABASE_KEY = os.getenv("SUPABASE_KEY")
    SUPABASE_BUCKET = os.getenv("SUPABASE_BUCKET", "vantrello")
    SUPABASE_PREFIX = os.getenv("SUPABASE_PREFIX", "snapshots/")
    SNAPSHOTS_DIR = os.getenv("SNAPSHOTS_DIR", "snapshots")

    # Trello API (para construir snapshots direto da API)
    TRELLO_KEY = os.getenv("TRELLO_KEY")
    TRELLO_TOKEN = os.getenv("TRELLO_TOKEN")
    USE_TRELLO = os.getenv("USE_TRELLO", "true").lower() == "true"

    # Configurações de Logging
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
    LOG_PREFIX = os.getenv("LOG_PREFIX", "logs/")
    ENABLE_LOG_UPLOAD = os.getenv("ENABLE_LOG_UPLOAD", "true").lower() == "true"
