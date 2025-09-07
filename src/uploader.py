from supabase import create_client
from pathlib import Path
from .logger import get_logger

class Uploader:
    def __init__(self, url: str, key: str, bucket: str, prefix: str):
        self.client = create_client(url, key)
        self.bucket = bucket
        self.prefix = prefix.rstrip("/") + "/" if prefix and not prefix.endswith("/") else prefix
        self.logger = get_logger()
        self.logger.info(f"Uploader inicializado - Bucket: {bucket}, Prefix: {prefix}")

    def upload_file(self, local_path: str):
        try:
            self.logger.info(f"Iniciando upload: {local_path}")
            name = Path(local_path).name
            remote = f"{self.prefix}{name}" if self.prefix else name

            # Verificar se arquivo existe
            if not Path(local_path).exists():
                raise FileNotFoundError(f"Arquivo não encontrado: {local_path}")

            file_size = Path(local_path).stat().st_size
            self.logger.info(f"Uploading {name} ({file_size} bytes) para {remote}")

            with open(local_path, "rb") as fh:
                self.client.storage.from_(self.bucket).upload(
                    path=remote,
                    file=fh,
                    file_options={"content-type": "application/octet-stream", "upsert": "true"},
                )

            self.logger.info(f"Upload concluído com sucesso: {remote}")
            return remote

        except Exception as e:
            self.logger.error(f"Falha no upload de {local_path}", e)
            raise
