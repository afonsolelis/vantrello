from .config import Config
from .orchestrator import Orchestrator
from .logger import init_logger, get_logger

def main():
    # Inicializar logger
    logger = init_logger(
        Config.SUPABASE_URL,
        Config.SUPABASE_KEY,
        Config.SUPABASE_BUCKET,
        Config.LOG_PREFIX
    )

    try:
        logger.info("=== INICIANDO PIPELINE VANTRELLO ===")
        logger.log_step("Pipeline", "started", {"config": {
            "source": "trello",
            "supabase_bucket": Config.SUPABASE_BUCKET,
            "log_level": Config.LOG_LEVEL
        }})

        # Executar pipeline
        orch = Orchestrator(Config)
        duck_path, remote = orch.run()

        # Log de sucesso
        logger.log_step("Pipeline", "completed", {
            "snapshot_local": duck_path,
            "upload_remote": remote
        })
        logger.info("=== PIPELINE CONCLUÍDO COM SUCESSO ===")

        print("Snapshot local:", duck_path)
        print("Upload remoto:", remote)

    except Exception as e:
        logger.critical("Falha crítica no pipeline", e)
        logger.log_step("Pipeline", "failed", {"error": str(e)})
        raise

    finally:
        # Upload do log se habilitado
        if Config.ENABLE_LOG_UPLOAD:
            log_remote = logger.upload_log()
            if log_remote:
                print(f"Log enviado para: {log_remote}")

        # Limpeza
        logger.cleanup()

if __name__ == "__main__":
    main()
