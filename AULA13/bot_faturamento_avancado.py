"""
Laboratório 13: Arquitetura Orientada a Filas, Processamento Assíncrono e Resiliência.
Autor: Vinicius Montagner
RA: 6326020
"""

import asyncio
import csv
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import queue
import random
import threading
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

# Caminhos de diretórios e arquivos
BASE_DIR = Path(__file__).resolve().parent
CSV_PATH = BASE_DIR.parent / "AULA07" / "notas_alunos.csv"
LOG_PATH = BASE_DIR / "app_rpa.log"


def configurar_logger() -> logging.Logger:
    """Configura o logger corporativo com RotatingFileHandler (1MB) e saída no console."""
    logger = logging.getLogger("RPA_Notas_Avancado")
    logger.setLevel(logging.INFO)

    if not logger.handlers:
        formato = logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(threadName)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

        # Rotação de log com limite de 1 MB (1024 * 1024 bytes) e 3 backups
        file_handler = RotatingFileHandler(
            LOG_PATH,
            maxBytes=1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setFormatter(formato)

        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formato)

        logger.addHandler(file_handler)
        logger.addHandler(console_handler)

    return logger


logger = configurar_logger()


class ErroConexaoPortal(Exception):
    """Exceção customizada para simular instabilidade de rede no portal acadêmico."""


def limpar_nota(valor: str | None) -> float:
    """
    Higieniza o valor bruto da nota lida do CSV.
    Converte strings inválidas ('FALTOU', 'N/A', vazios) para 0.0.
    """
    if valor is None:
        return 0.0

    texto = valor.strip().upper().replace(",", ".")
    if texto in ("", "FALTOU", "N/A", "NAN", "NULL", "-"):
        return 0.0

    try:
        nota = float(texto)
        return max(0.0, min(10.0, nota))
    except ValueError:
        return 0.0


def calcular_resultado(registro: dict) -> dict:
    """
    Calcula as médias bimestrais (Nota peso 8 + TF peso 2),
    a média final e define o status (APROVADO >= 6.0 / REPROVADO).
    """
    # Normaliza chaves do dicionário para evitar problemas com espaços extras no cabeçalho
    dados = {k.strip().lower(): v for k, v in registro.items() if k is not None}

    ra = dados.get("ra", "SEM_RA").strip()
    nome = dados.get("nome", "Aluno Desconhecido").strip()

    # Mapeamento flexível das colunas do CSV da Aula 07
    n1 = limpar_nota(dados.get("nota1") or dados.get("n1") or dados.get("b1"))
    tf1 = limpar_nota(dados.get("tf1") or dados.get("trabalho1"))
    n2 = limpar_nota(dados.get("nota2") or dados.get("n2") or dados.get("b2"))
    tf2 = limpar_nota(dados.get("tf2") or dados.get("trabalho2"))

    media_b1 = (n1 * 0.8) + (tf1 * 0.2)
    media_b2 = (n2 * 0.8) + (tf2 * 0.2)
    media_final = round((media_b1 + media_b2) / 2, 2)
    status = "APROVADO" if media_final >= 6.0 else "REPROVADO"

    return {
        "ra": ra,
        "nome": nome,
        "media_b1": round(media_b1, 2),
        "media_b2": round(media_b2, 2),
        "media_final": media_final,
        "status": status,
    }


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=4),
    retry=retry_if_exception_type(ErroConexaoPortal),
    before_sleep=before_sleep_log(logger, logging.WARNING),
    reraise=True,
)
async def lancar_nota_portal(resultado: dict) -> None:
    """
    Simula o envio assíncrono das notas para o portal com falha aleatória de rede.
    Aplica Retry Pattern com até 3 tentativas usando tenacity.
    """
    await asyncio.sleep(0.3)  # Simula latência de I/O de rede

    # Simula 40% de chance de falha de rede para exercitar o Retry
    if random.random() < 0.4:
        raise ErroConexaoPortal(
            f"Timeout ao conectar no portal para o RA {resultado['ra']}."
        )

    logger.info(
        "[SUCESSO PORTAL] RA: %s | Aluno: %s | Média Final: %.2f | Status: %s",
        resultado["ra"],
        resultado["nome"],
        resultado["media_final"],
        resultado["status"],
    )


def produtor(fila: queue.Queue, caminho_csv: Path, limite: int = 10) -> None:
    """Lê os primeiros N registros do CSV e enfileira na queue.Queue."""
    logger.info("Produtor iniciado. Lendo arquivo: %s", caminho_csv)

    if not caminho_csv.exists():
        logger.error("Arquivo CSV não encontrado em: %s", caminho_csv)
        fila.put(None)
        return

    enfileirados = 0
    try:
        with open(caminho_csv, mode="r", encoding="utf-8-sig") as arquivo:
            leitor = csv.DictReader(arquivo, delimiter=";")
            for linha in leitor:
                if enfileirados >= limite:
                    break
                fila.put(linha)
                enfileirados += 1
                logger.info(
                    "Produtor enfileirou registro %d/%d.", enfileirados, limite
                )
    except Exception as exc:
        logger.exception("Erro crítico na leitura do CSV: %s", exc)
    finally:
        # Sentinela para sinalizar ao consumidor que a produção encerrou
        fila.put(None)
        logger.info("Produtor finalizado. Total enfileirado: %d", enfileirados)


async def processar_item_consumidor(registro_bruto: dict) -> None:
    """Processa a limpeza, cálculo e envio com tratamento de falha definitiva."""
    resultado = calcular_resultado(registro_bruto)
    try:
        await lancar_nota_portal(resultado)
    except ErroConexaoPortal as exc:
        logger.error(
            "[FALHA DEFINITIVA] Não foi possível lançar RA %s (%s) após 3 tentativas: %s",
            resultado["ra"],
            resultado["nome"],
            exc,
        )


def consumidor(fila: queue.Queue) -> None:
    """
    Worker que retira itens da fila e executa o loop assíncrono (asyncio)
    para processar e lançar as notas no portal.
    """
    logger.info("Consumidor iniciado e aguardando itens na fila...")
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    try:
        while True:
            item = fila.get()
            if item is None:
                fila.task_done()
                logger.info("Sinal de encerramento recebido pelo Consumidor.")
                break

            loop.run_until_complete(processar_item_consumidor(item))
            fila.task_done()
    finally:
        loop.close()
        logger.info("Consumidor finalizado.")


def main() -> None:
    """Orquestra a execução paralela entre Produtor e Consumidor."""
    logger.info("=== Iniciando Pipeline RPA - Lab 13 (RA: 6326020) ===")
    fila_alunos: queue.Queue = queue.Queue()

    thread_produtor = threading.Thread(
        target=produtor,
        args=(fila_alunos, CSV_PATH, 10),
        name="Thread-Produtor",
    )
    thread_consumidor = threading.Thread(
        target=consumidor,
        args=(fila_alunos,),
        name="Thread-Consumidor",
    )

    thread_produtor.start()
    thread_consumidor.start()

    thread_produtor.join()
    fila_alunos.join()
    thread_consumidor.join()

    logger.info("=== Pipeline RPA finalizado com sucesso ===")


if __name__ == "__main__":
    main() 
                                                                                                                                                               
