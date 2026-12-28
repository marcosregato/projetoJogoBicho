import logging
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
NOTEBOOK = BASE_DIR / "estatisticaJogoBiho.ipynb"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("runJogoBicho")


def run_command(cmd: list[str], step: str) -> None:
    log.info("=" * 60)
    log.info("INÍCIO: %s", step)
    log.info("Comando: %s", " ".join(cmd))
    inicio = time.time()

    result = subprocess.run(cmd, cwd=BASE_DIR)

    duracao = time.time() - inicio
    if result.returncode != 0:
        log.error("FALHA em '%s' após %.1fs (código %d)", step, duracao, result.returncode)
        sys.exit(result.returncode)

    log.info("SUCESSO: %s concluído em %.1fs", step, duracao)


def run() -> None:
    log.info("Pipeline iniciado em %s", datetime.now().strftime("%d/%m/%Y %H:%M:%S"))
    log.info("Diretório: %s", BASE_DIR)

    # 1. Executa o scraping e salva os resultados no banco
    run_command(
        [sys.executable, "scraper.py"],
        "Scraping (scraper.py)",
    )

    # 2. Executa o notebook de estatísticas (atualiza as células com saídas)
    run_command(
        [
            sys.executable,
            "-m",
            "nbconvert",
            "--to",
            "notebook",
            "--execute",
            "--inplace",
            NOTEBOOK.name,
        ],
        f"Notebook ({NOTEBOOK.name})",
    )

    log.info("=" * 60)
    log.info("PIPELINE CONCLUÍDO com sucesso.")


if __name__ == "__main__":
    run()
