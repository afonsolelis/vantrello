from .trello_builder import TrelloDuckBuilder
from .uploader import Uploader
from .logger import get_logger

class Orchestrator:
    def __init__(self, cfg):
        self.cfg = cfg
        self.logger = get_logger()

    def run(self):
        try:
            # Build DuckDB direto do Trello
            self.logger.log_step("Trello Snapshot", "started")
            duck_path = TrelloDuckBuilder(self.cfg.TRELLO_KEY, self.cfg.TRELLO_TOKEN, self.cfg.SNAPSHOTS_DIR).build()
            self.logger.log_step("Trello Snapshot", "completed", {"duckdb_path": duck_path})

            # 3) upload supabase
            self.logger.log_step("Supabase Upload", "started")
            uploader = Uploader(self.cfg.SUPABASE_URL, self.cfg.SUPABASE_KEY,
                                self.cfg.SUPABASE_BUCKET, self.cfg.SUPABASE_PREFIX)
            remote = uploader.upload_file(duck_path)
            self.logger.log_step("Supabase Upload", "completed", {
                "remote_path": remote
            })

            return duck_path, remote

        except Exception as e:
            self.logger.error(f"Erro no orchestrator: {str(e)}", e)
            raise
