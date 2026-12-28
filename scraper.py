"""
Módulo de web scraping para resultados do Jogo do Bicho
"""

import logging
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.common.exceptions import NoSuchElementException, TimeoutException
from config import BASE_URL, IMPLICIT_WAIT, SCRAPING_TIMEOUT, DIC_HORARIO, DIC_GRUPO_BICHOS

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

DEBUG_SCREENSHOT = Path(__file__).parent / "scraping_debug.png"


class JogoBichoScraper:
    """
    Classe responsável por extrair resultados do Jogo do Bicho
    """
    
    def __init__(self, headless: bool = True):
        """
        Inicializa o scraper
        """
        self.driver = None
        self.headless = headless
        self._init_driver()
    
    def _init_driver(self):
        """
        Inicializa o WebDriver Chrome
        """
        try:
            options = webdriver.ChromeOptions()
            if self.headless:
                options.add_argument('--headless=new')
            options.add_argument('--no-sandbox')
            options.add_argument('--disable-dev-shm-usage')
            options.add_argument('--disable-gpu')
            options.add_argument('--disable-blink-features=AutomationControlled')
            options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
            
            log.info("Inicializando Chrome (headless=%s)...", self.headless)
            self.driver = webdriver.Chrome(options=options)
            self.driver.set_page_load_timeout(300)
            self.driver.implicitly_wait(IMPLICIT_WAIT)
            log.info("WebDriver iniciado com sucesso.")
        except Exception as e:
            log.error("Erro ao inicializar WebDriver: %s", e)
            raise Exception(f"Erro ao inicializar WebDriver: {e}")
    
    def get_resultados(self) -> Optional[List[Dict]]:
        """
        Extrai resultados do site e retorna dados estruturados
        """
        if not self.driver:
            self._init_driver()
        
        try:
            log.info("Acessando %s ...", BASE_URL)
            self.driver.get(BASE_URL)
            log.info("Página carregada. URL atual: %s | Título: %s",
                     self.driver.current_url, self.driver.title)
            return self._extract_table_data()
        except TimeoutException:
            log.error("Timeout ao carregar a página: %s", BASE_URL)
            return None
        except Exception as e:
            log.error("Erro ao acessar site: %s", e)
            return None
    
    def _extract_table_data(self) -> Optional[List[Dict]]:
        """
        Extrai dados da tabela de resultados
        """
        try:
            table = self.driver.find_element(By.XPATH, "//table[@class='twelve']")
            rows = table.find_elements(By.TAG_NAME, "tr")
            log.info("Encontradas %d linhas na tabela de resultados.", len(rows))
        except NoSuchElementException:
            log.error("Tabela de resultados não encontrada.")
            self._salvar_debug()
            return None
        except Exception as e:
            log.error("Erro inesperado ao encontrar tabela: %s", e)
            self._salvar_debug()
            return None
        
        # A tabela é uma matriz: 1ª linha = horários (PPT, PTM, PT, ...),
        # demais linhas = prêmios (1 a 7) e células no formato "milhar-grupo"
        header_cells = rows[0].find_elements(By.TAG_NAME, "th")
        if not header_cells:
            header_cells = rows[0].find_elements(By.TAG_NAME, "td")
        textos_header = [c.text.strip() for c in header_cells]
        siglas = [s for s in textos_header[1:] if s]  # ignora a coluna de prêmios
        log.info("Horários encontrados no cabeçalho: %s", siglas)

        resultados = []

        for i, row in enumerate(rows[1:], start=1):
            try:
                cols = row.find_elements(By.TAG_NAME, "td")
                textos = [c.text.strip() for c in cols]
                if len(textos) < 2:
                    continue

                premio = textos[0]
                for idx, valor in enumerate(textos[1:]):
                    sigla = siglas[idx] if idx < len(siglas) else None
                    resultado = self._processar_celula_resultado(premio, sigla, valor)
                    if resultado:
                        resultados.append(resultado)
            except Exception as e:
                log.error("Erro ao processar linha %d: %s", i, e)
                continue

        log.info("Total de resultados extraídos: %d", len(resultados))
        return resultados

    def _salvar_debug(self):
        """
        Salva screenshot e informações da página para diagnóstico
        """
        try:
            self.driver.save_screenshot(str(DEBUG_SCREENSHOT))
            log.info("Screenshot de debug salvo em: %s", DEBUG_SCREENSHOT)
            log.info("URL: %s | Título: %s", self.driver.current_url, self.driver.title)
            tabelas = self.driver.find_elements(By.TAG_NAME, "table")
            log.info("Tabelas encontradas na página: %d (classes: %s)",
                     len(tabelas),
                     [t.get_attribute("class") for t in tabelas][:10])
        except Exception as e:
            log.error("Falha ao coletar debug da página: %s", e)

    def _processar_celula_resultado(self, premio: str, sigla_hora: Optional[str],
                                    valor: str) -> Optional[Dict]:
        """
        Processa uma célula da tabela (formato "milhar-grupo", ex: "2149-13")
        """
        if not valor or "-" not in valor:
            return None

        try:
            milhar, grupo_num = [p.strip() for p in valor.split("-", 1)]

            # "0000-0" indica horário ainda não sorteado
            if milhar == "0000" or not milhar.isdigit() or len(milhar) != 4:
                return None

            premio_formatado = f"{premio}º" if premio.isdigit() else premio
            animal = self._determinar_animal(grupo_num)

            return {
                'premio': premio_formatado,
                'milhar': milhar,
                'centena': milhar[1:4],
                'dezena': milhar[2:4],
                'animal': animal,
                'grupo': grupo_num,
                'sigla_hora': sigla_hora,
            }
        except Exception as e:
            log.error("Erro ao processar célula '%s' (premio=%s, sigla=%s): %s",
                      valor, premio, sigla_hora, e)
            return None
    
    def _determinar_animal(self, grupo_numero: str) -> Optional[str]:
        """
        Determina o animal baseado no número do grupo (00-99)
        """
        if not grupo_numero or not grupo_numero.isdigit():
            return None
        
        grupo = int(grupo_numero) % 100
        
        # Mapeamento reverso: encontrar o animal baseado no grupo
        for animal, numeros in DIC_GRUPO_BICHOS.items():
            if grupo in numeros:
                return animal
        
        return None
    
    def get_horario_atual(self) -> Optional[str]:
        """
        Determina o horário/sigla atual baseado na hora atual
        """
        agora = datetime.now()
        hora_atual = agora.strftime("%H:%M")
        
        for sigla, horario in DIC_HORARIO.items():
            if horario == hora_atual:
                return sigla
        
        # Lógica para encontrar o horário mais próximo
        horas_ordenadas = sorted(DIC_HORARIO.items(), key=lambda x: x[1])
        
        for sigla, horario in horas_ordenadas:
            if hora_atual <= horario:
                return sigla
        
        # Se passar de todos os horários, retorna o primeiro do dia seguinte
        return horas_ordenadas[0][0] if horas_ordenadas else None
    
    def close(self):
        """
        Fecha o WebDriver
        """
        if self.driver:
            self.driver.quit()
            self.driver = None
            log.info("WebDriver encerrado.")
    
    def __enter__(self):
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()


def salvar_resultados_no_banco(conn, resultados: List[Dict], sigla_hora: str = None):
    """
    Salva os resultados extraídos no banco de dados, agrupados por sigla_hora
    """
    from database import insert_datajogo, insert_numero, insert_grupo

    if not resultados:
        log.warning("Nenhum resultado para salvar")
        return

    data_atual = datetime.now().strftime("%d/%m/%Y")

    # Agrupa os resultados por horário (cada coluna da tabela é um horário)
    por_horario: Dict[str, List[Dict]] = {}
    for resultado in resultados:
        sigla = resultado.get('sigla_hora') or sigla_hora or 'PT'
        por_horario.setdefault(sigla, []).append(resultado)

    try:
        for sigla, itens in por_horario.items():
            # Evita duplicar: pula se já existe datajogo para hoje + sigla
            cur = conn.execute(
                "SELECT 1 FROM datajogo WHERE dt_jogo = ? AND sigla_hora = ? LIMIT 1",
                (data_atual, sigla),
            )
            if cur.fetchone():
                log.info("%s - %s: já existe no banco, ignorando.", data_atual, sigla)
                continue

            horario = DIC_HORARIO.get(sigla, '14:00')

            # Inserir registro na tabela datajogo
            data_id = insert_datajogo(conn, data_atual, horario, sigla)

            # Inserir cada resultado do horário
            for resultado in itens:
                result_id = insert_numero(
                    conn, data_id,
                    resultado['milhar'],
                    resultado['centena'],
                    resultado['dezena']
                )

                insert_grupo(
                    conn, data_id, result_id,
                    resultado['premio'],
                    resultado['animal']
                )

            log.info("Salvos %d resultados para %s - %s (%s)",
                     len(itens), data_atual, sigla, horario)

    except Exception as e:
        log.error("Erro ao salvar resultados no banco: %s", e)
        conn.rollback()
        raise


def main():
    """
    Entry point: executa o scraping do dia e salva no banco.
    Uso: python scraper.py
    """
    from database import get_connection, init_db

    with get_connection() as conn:
        init_db(conn)

        with JogoBichoScraper() as scraper:
            resultados = scraper.get_resultados()

        if resultados:
            salvar_resultados_no_banco(conn, resultados)
            log.info("Scraping concluído com sucesso!")
        else:
            log.warning("Nenhum resultado encontrado no scraping")


if __name__ == "__main__":
    main()
