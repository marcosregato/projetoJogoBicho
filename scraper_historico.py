"""
Scraper do arquivo histórico do Jogo do Bicho (ojogodobicho.com/resultado/).

Coleta os resultados dos últimos dias e atualiza o banco de dados SQLite,
evitando duplicar registros já existentes.
"""

import argparse
import logging
import re
import sys
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from config import BASE_URL, DIC_HORARIO
from database import get_connection, init_db, insert_datajogo, insert_numero, insert_grupo
from scraper import JogoBichoScraper

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("scraper_historico")

RESULTADO_URL = "https://www.ojogodobicho.com/resultado/"
SIGLAS_VALIDAS = {"PPT", "PTM", "PT", "PTV", "PTN", "COR", "FED"}


def get_datas_disponiveis(driver, limite: int) -> List[str]:
    """
    Abre a página de resultados e retorna as URLs dos últimos dias disponíveis.
    """
    log.info("Acessando arquivo de resultados: %s", RESULTADO_URL)
    driver.get(RESULTADO_URL)
    WebDriverWait(driver, 30).until(
        EC.presence_of_element_located((By.TAG_NAME, "a"))
    )
    time.sleep(2)

    urls = []
    for a in driver.find_elements(By.TAG_NAME, "a"):
        href = a.get_attribute("href") or ""
        texto = a.text.strip()
        # Links de data têm formato DD/MM/YYYY e apontam para /resultado/AAAA/MM/DD/
        if re.fullmatch(r"\d{2}/\d{2}/\d{4}", texto) and "/resultado/" in href:
            urls.append(href)

    # Remove duplicatas mantendo a ordem (mais recente primeiro)
    urls_unicas = list(dict.fromkeys(urls))
    log.info("Encontradas %d datas no arquivo; usando as %d mais recentes.",
             len(urls_unicas), min(limite, len(urls_unicas)))
    return urls_unicas[:limite]


def _dt_jogo_from_url(url: str) -> str:
    """Converte /resultado/AAAA/MM/DD/ para DD/MM/YYYY."""
    m = re.search(r"/resultado/(\d{4})/(\d{2})/(\d{2})/", url)
    if not m:
        return ""
    return f"{m.group(3)}/{m.group(2)}/{m.group(1)}"


def extrair_resultados_do_dia(driver, url: str) -> Tuple[str, List[Dict]]:
    """
    Extrai todos os resultados de uma página de dia específico.
    Retorna (data_ddmmyyyy, lista de resultados com sigla_hora e horario).
    """
    dt_jogo = _dt_jogo_from_url(url)
    if not dt_jogo:
        log.warning("URL fora do padrão esperado, ignorando: %s", url)
        return "", []

    try:
        driver.get(url)
    except Exception as e:
        # Em timeout o DOM geralmente já carregou; segue com o que estiver na página
        log.warning("  Timeout/erro ao carregar %s: %s", url, e)

    try:
        WebDriverWait(driver, 60).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "table.twelve"))
        )
    except Exception:
        log.warning("  Nenhuma tabela encontrada em %s", url)
        return dt_jogo, []
    time.sleep(1)

    resultados = []
    tabelas = driver.find_elements(By.CSS_SELECTOR, "table.twelve")
    log.info("  %s: %d tabela(s) encontrada(s).", dt_jogo, len(tabelas))

    for tabela in tabelas:
        try:
            caption = tabela.find_element(By.TAG_NAME, "caption")
            texto_caption = caption.text.strip()

            # Caption no formato "PPT (09:30) – 27/12/2026"
            m_sigla = re.match(r"\s*([A-Z]{2,5})\b\s*(?:\(([^)]*)\))?", texto_caption)
            if not m_sigla:
                continue
            sigla = m_sigla.group(1)
            if sigla not in SIGLAS_VALIDAS:
                continue

            horario = m_sigla.group(2) or DIC_HORARIO.get(sigla, "")

            for row in tabela.find_elements(By.TAG_NAME, "tr"):
                cols = row.find_elements(By.TAG_NAME, "td")
                if not cols:
                    continue  # pula o cabeçalho (th)
                textos = [c.text.strip() for c in cols]
                if len(textos) < 5:
                    continue

                premio, milhar, centena, grupo, bicho = textos[:5]
                if not milhar.isdigit() or len(milhar) != 4:
                    continue

                resultados.append({
                    "premio": premio,
                    "milhar": milhar,
                    "centena": centena if centena.isdigit() else milhar[1:4],
                    "dezena": milhar[2:4],
                    "animal": bicho,
                    "grupo": grupo,
                    "sigla_hora": sigla,
                    "horario": horario,
                })
        except Exception as e:
            log.error("  Erro ao processar tabela de %s: %s", dt_jogo, e)
            continue

    return dt_jogo, resultados


def datajogo_existe(conn, dt_jogo: str, sigla_hora: str) -> bool:
    """Verifica se já existe registro para a data+horário (evita duplicatas)."""
    cur = conn.execute(
        "SELECT 1 FROM datajogo WHERE dt_jogo = ? AND sigla_hora = ? LIMIT 1",
        (dt_jogo, sigla_hora),
    )
    return cur.fetchone() is not None


def salvar_resultados_historico(conn, dt_jogo: str, resultados: List[Dict]) -> Tuple[int, int]:
    """
    Salva resultados de um dia, agrupados por sigla_hora.
    Retorna (datajogos inseridos, resultados inseridos).
    """
    if not resultados:
        return 0, 0

    por_horario: Dict[str, List[Dict]] = {}
    for r in resultados:
        por_horario.setdefault(r["sigla_hora"], []).append(r)

    datas_inseridas = 0
    total_resultados = 0
    for sigla, itens in por_horario.items():
        if datajogo_existe(conn, dt_jogo, sigla):
            log.info("  %s - %s: já existe no banco, ignorando.", dt_jogo, sigla)
            continue

        horario = itens[0].get("horario") or DIC_HORARIO.get(sigla, "")
        data_id = insert_datajogo(conn, dt_jogo, horario, sigla)

        for r in itens:
            result_id = insert_numero(conn, data_id, r["milhar"], r["centena"], r["dezena"])
            insert_grupo(conn, data_id, result_id, r["premio"], r["animal"])

        log.info("  %s - %s (%s): salvos %d resultados.",
                 dt_jogo, sigla, horario, len(itens))
        datas_inseridas += 1
        total_resultados += len(itens)

    return datas_inseridas, total_resultados


def run(dias: int = 30) -> None:
    inicio = datetime.now()
    log.info("Iniciando scraping do histórico (%d dias)...", dias)

    with get_connection() as conn:
        init_db(conn)

        with JogoBichoScraper() as scraper:
            urls = get_datas_disponiveis(scraper.driver, dias)

            total_dias = 0
            total_resultados = 0
            for url in urls:
                try:
                    dt_jogo, resultados = extrair_resultados_do_dia(scraper.driver, url)
                    if not dt_jogo or not resultados:
                        log.warning("  Nenhum resultado em %s", url)
                        continue
                    n_datas, n_resultados = salvar_resultados_historico(conn, dt_jogo, resultados)
                    total_dias += n_datas
                    total_resultados += n_resultados
                except Exception as e:
                    log.error("  Erro ao processar %s: %s", url, e)
                    continue

    duracao = (datetime.now() - inicio).total_seconds()
    log.info("Histórico concluído em %.1fs: %d horários inseridos, %d resultados salvos.",
             duracao, total_dias, total_resultados)


def main():
    parser = argparse.ArgumentParser(
        description="Baixa os últimos resultados do arquivo do Jogo do Bicho"
    )
    parser.add_argument("--dias", type=int, default=30,
                        help="Quantidade de dias mais recentes a coletar (padrão: 30)")
    args = parser.parse_args()

    try:
        run(dias=args.dias)
    except KeyboardInterrupt:
        log.warning("Interrompido pelo usuário.")
        sys.exit(130)


if __name__ == "__main__":
    main()
