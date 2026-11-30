"""
LAB 13
"""

from __future__ import annotations

import csv
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import queue
import random
import threading
import time
from typing import Optional

from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

ARQUIVO_CSV = Path(__file__).resolve().parent.parent / "AULA07" / "notas_alunos.csv"
ARQUIVO_LOG = Path("app_rpa.log")
LIMITE_ALUNOS = 10
MEDIA_APROVACAO = 6.0
PESO_NOTA = 0.8
MAX_BYTES_LOG = 1024 * 1024  # 1 MB
BACKUP_COUNT_LOG = 3
TAXA_FALHA_REDE = 0.35

logger = logging.getLogger("bot_faturamento_avancado")


def configurar_logger() -> logging.Logger:
    """Configura log rotativo (1 MB) em app_rpa.log e saida no console."""
    logger.setLevel(logging.INFO)
    if logger.handlers:
        return logger

    formato = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(threadName)s | %(message)s"
    )

    file_handler = RotatingFileHandler(
        ARQUIVO_LOG,
        maxBytes=MAX_BYTES_LOG,
        backupCount=BACKUP_COUNT_LOG,
        encoding="utf-8",
    )
    file_handler.setFormatter(formato)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formato)

    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    return logger


def limpar_nome(nome_bruto: Optional[str]) -> str:
    """Remove espacos duplicados e padroniza capitalizacao do nome."""
    if not nome_bruto or not nome_bruto.strip():
        return "ALUNO DESCONHECIDO"
    return " ".join(nome_bruto.split()).title()


def limpar_ra(ra_bruto: Optional[str]) -> str:
    """Padroniza o RA removendo espacos extras ou sinalizando ausencia."""
    ra_limpo = (ra_bruto or "").strip()
    return ra_limpo if ra_limpo else "SEM_RA"


def converter_nota(valor_bruto: Optional[str]) -> float:
    """Converte string de nota suja para float; valores invalidos retornam 0.0."""
    texto = (valor_bruto or "").strip().replace(",", ".")
    if not texto:
        return 0.0
    try:
        valor = float(texto)
    except ValueError:
        return 0.0
    return valor if valor >= 0.0 else 0.0


def calcular_resultado_aluno(registro: dict[str, str]) -> dict[str, object]:
    """Limpa os campos de um aluno e calcula medias bimestrais, final e status."""
    nota1 = converter_nota(registro.get("Nota01"))
    tf1 = converter_nota(registro.get("TF01"))
    nota2 = converter_nota(registro.get("Nota02"))
    tf2 = converter_nota(registro.get("TF02"))

    media_b1 = round((nota1 * PESO_NOTA) + tf1, 2)
    media_b2 = round((nota2 * PESO_NOTA) + tf2, 2)
    media_final = round((media_b1 + media_b2) / 2.0, 2)
    status = "APROVADO" if media_final >= MEDIA_APROVACAO else "REPROVADO"

    return {
        "nome": limpar_nome(registro.get("Nome")),
        "ra": limpar_ra(registro.get("RA")),
        "media_b1": media_b1,
        "media_b2": media_b2,
        "media_final": media_final,
        "status": status,
    }


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=0.2, min=0.2, max=1.0),
    retry=retry_if_exception_type(ConnectionError),
    before_sleep=before_sleep_log(logger, logging.WARNING),
    reraise=True,
)
def lancar_nota_portal(resultado: dict[str, object]) -> None:
    """Simula envio de nota ao portal com instabilidade de rede e ate 3 tentativas."""
    time.sleep(0.05)
    if random.random() < TAXA_FALHA_REDE:
        raise ConnectionError(
            f"Timeout ao enviar notas de {resultado['nome']} (RA: {resultado['ra']})."
        )

    logger.info(
        "[LANCADO] %s (RA: %s) | B1: %.2f | B2: %.2f | Final: %.2f | %s",
        resultado["nome"],
        resultado["ra"],
        resultado["media_b1"],
        resultado["media_b2"],
        resultado["media_final"],
        resultado["status"],
    )


def produtor(
    fila: queue.Queue[Optional[dict[str, str]]],
    caminho_csv: Path,
    limite: int = LIMITE_ALUNOS,
) -> None:
    """Le os primeiros registros do CSV e enfileira cada aluno para processamento."""
    logger.info("[PRODUTOR] Lendo base: %s", caminho_csv)
    with caminho_csv.open("r", encoding="utf-8", newline="") as arquivo:
        leitor = csv.DictReader(arquivo, delimiter=";")
        for indice, linha in enumerate(leitor):
            if indice >= limite:
                break
            fila.put(linha)
            logger.info(
                "[PRODUTOR] Enfileirado aluno #%d: %s",
                indice + 1,
                limpar_nome(linha.get("Nome")),
            )

    fila.put(None)
    logger.info("[PRODUTOR] Enfileiramento concluido (sentinela enviado).")


def consumidor(fila: queue.Queue[Optional[dict[str, str]]]) -> dict[str, int]:
    """Worker que consome a fila, calcula medias e envia resultados com resiliencia."""
    resumo = {"processados": 0, "sucessos": 0, "falhas": 0}

    while True:
        registro = fila.get()
        try:
            if registro is None:
                logger.info("[CONSUMIDOR] Sentinela recebido. Encerrando worker.")
                break

            resultado = calcular_resultado_aluno(registro)
            resumo["processados"] += 1
            lancar_nota_portal(resultado)
            resumo["sucessos"] += 1
        except ConnectionError as erro:
            resumo["falhas"] += 1
            logger.error("[FALHA DEFINITIVA] Esgotadas 3 tentativas: %s", erro)
        finally:
            fila.task_done()

    return resumo


def main() -> None:
    """Orquestra o pipeline Produtor-Consumidor com fila e logs rotativos."""
    configurar_logger()
    logger.info("=== INICIO DO PIPELINE RPA (LAB 13) ===")

    fila_alunos: queue.Queue[Optional[dict[str, str]]] = queue.Queue()
    estatisticas: dict[str, int] = {}

    def executar_consumidor() -> None:
        estatisticas.update(consumidor(fila_alunos))

    thread_produtor = threading.Thread(
        target=produtor,
        args=(fila_alunos, ARQUIVO_CSV, LIMITE_ALUNOS),
        name="Produtor",
    )
    thread_consumidor = threading.Thread(
        target=executar_consumidor,
        name="Consumidor",
    )

    thread_produtor.start()
    thread_consumidor.start()

    thread_produtor.join()
    fila_alunos.join()
    thread_consumidor.join()

    logger.info(
        "=== FIM DO PIPELINE | Processados: %d | Sucessos: %d | Falhas: %d ===",
        estatisticas.get("processados", 0),
        estatisticas.get("sucessos", 0),
        estatisticas.get("falhas", 0),
    )


if __name__ == "__main__":
    main()
