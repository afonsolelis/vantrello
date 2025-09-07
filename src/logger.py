import logging
import os
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Optional
from supabase import create_client


class SupabaseLogger:
    def __init__(self, supabase_url: str, supabase_key: str, bucket: str = "vantrello", log_prefix: str = "logs/"):
        self.client = create_client(supabase_url, supabase_key)
        self.bucket = bucket
        self.log_prefix = log_prefix.rstrip("/") + "/" if log_prefix and not log_prefix.endswith("/") else log_prefix
        self.session_id = str(int(time.time() * 1000))  # ID único da sessão
        self.log_file = f"vantrello_log_{self.session_id}.log"
        self.log_path = Path(self.log_file)

        # Configurar logging
        self._setup_logging()

    def _setup_logging(self):
        """Configura o sistema de logging"""
        # Criar logger
        self.logger = logging.getLogger('vantrello')
        self.logger.setLevel(logging.DEBUG)

        # Limpar handlers existentes
        self.logger.handlers.clear()

        # Handler para arquivo
        file_handler = logging.FileHandler(self.log_path, encoding='utf-8')
        file_handler.setLevel(logging.DEBUG)

        # Handler para console
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)

        # Formato das mensagens
        formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )

        file_handler.setFormatter(formatter)
        console_handler.setFormatter(formatter)

        # Adicionar handlers
        self.logger.addHandler(file_handler)
        self.logger.addHandler(console_handler)

        # Log inicial
        self.logger.info(f"Iniciando sessão de backup - ID: {self.session_id}")

    def debug(self, message: str):
        """Log de debug"""
        self.logger.debug(message)

    def info(self, message: str):
        """Log de informação"""
        self.logger.info(message)

    def warning(self, message: str):
        """Log de aviso"""
        self.logger.warning(message)

    def error(self, message: str, exception: Optional[Exception] = None):
        """Log de erro"""
        if exception:
            self.logger.error(f"{message} - Exception: {str(exception)}", exc_info=True)
        else:
            self.logger.error(message)

    def critical(self, message: str, exception: Optional[Exception] = None):
        """Log crítico"""
        if exception:
            self.logger.critical(f"{message} - Exception: {str(exception)}", exc_info=True)
        else:
            self.logger.critical(message)

    def log_step(self, step: str, status: str = "started", details: Optional[dict] = None):
        """Log de etapas do processo"""
        message = f"STEP: {step} - STATUS: {status.upper()}"
        if details:
            message += f" - DETAILS: {json.dumps(details, ensure_ascii=False)}"

        if status.lower() in ["error", "failed", "critical"]:
            self.error(message)
        elif status.lower() in ["warning", "warn"]:
            self.warning(message)
        else:
            self.info(message)

    def upload_log(self) -> Optional[str]:
        """Faz upload do arquivo de log para o Supabase"""
        try:
            if not self.log_path.exists():
                self.warning("Arquivo de log não encontrado para upload")
                return None

            # Nome do arquivo remoto
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            remote_name = f"vantrello_log_{timestamp}_{self.session_id}.log"
            remote_path = f"{self.log_prefix}{remote_name}"

            # Upload do arquivo
            with open(self.log_path, "rb") as f:
                self.client.storage.from_(self.bucket).upload(
                    path=remote_path,
                    file=f,
                    file_options={
                        "content-type": "text/plain",
                        "upsert": "true"
                    }
                )

            self.info(f"Log enviado para Supabase: {remote_path}")
            return remote_path

        except Exception as e:
            print(f"ERRO: Falha ao fazer upload do log: {str(e)}")
            return None

    def cleanup(self):
        """Limpa o arquivo de log local"""
        try:
            if self.log_path.exists():
                self.log_path.unlink()
                self.info("Arquivo de log local removido")
        except Exception as e:
            print(f"AVISO: Não foi possível remover arquivo de log local: {str(e)}")

    def get_session_info(self) -> dict:
        """Retorna informações da sessão atual"""
        return {
            "session_id": self.session_id,
            "log_file": self.log_file,
            "start_time": datetime.now().isoformat()
        }


# Instância global do logger (será inicializada no main)
logger: Optional[SupabaseLogger] = None


def get_logger() -> SupabaseLogger:
    """Retorna a instância global do logger"""
    if logger is None:
        raise RuntimeError("Logger não foi inicializado. Chame init_logger() primeiro.")
    return logger


def init_logger(supabase_url: str, supabase_key: str, bucket: str = "vantrello", log_prefix: str = "logs/"):
    """Inicializa o logger global"""
    global logger
    logger = SupabaseLogger(supabase_url, supabase_key, bucket, log_prefix)
    return logger
