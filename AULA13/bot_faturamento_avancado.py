"""
Lab 13 - Arquitetura Orientada a Filas, Processamento Assíncrono e Resiliência
Produtor-Consumidor com queue.Queue + RotatingFileHandler + Retry (tenacity)
"""

import csv
import logging
import queue
import random
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from tenacity import retry, stop_after_attempt, wait_fixed, before_log, after_log

# ---------------------------------------------------------------------------
# 1. CONFIGURAÇÃO DE LOGGING COM RotatingFileHandler
# ---------------------------------------------------------------------------

LOG_FILE = Path(__file__).parent / "app_rpa.log"
MAX_BYTES = 1 * 1024 * 1024  # 1 MB
BACKUP_COUNT = 3

logger = logging.getLogger("rpa_lab13")
logger.setLevel(logging.DEBUG)

# Handler rotativo (arquivo)
file_handler = RotatingFileHandler(
    LOG_FILE,
    maxBytes=MAX_BYTES,
    backupCount=BACKUP_COUNT,
    encoding="utf-8",
)
file_handler.setLevel(logging.DEBUG)
file_handler.setFormatter(
    logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
)

# Handler de console
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(
    logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
)

logger.addHandler(file_handler)
logger.addHandler(console_handler)

# ---------------------------------------------------------------------------
# 2. CAMINHOS
# ---------------------------------------------------------------------------

CSV_PATH = Path(__file__).parent.parent / "AULA07" / "notas_alunos.csv"
NUMERO_ALUNOS = 10

# ---------------------------------------------------------------------------
# 3. LIMPEZA E CÁLCULO DE NOTAS
# ---------------------------------------------------------------------------


def limpar_nota(valor: str) -> float:
    """
    Converte uma string de nota em float.
    Retorna 0.0 para valores inválidos (FALTOU, N/A, vazio, falta, '-').
    Aceita tanto ',' quanto '.' como separador decimal.
    Aplica clamping: notas acima de 10 são ajustadas para 10.
    """
    if valor is None:
        return 0.0
    texto = str(valor).strip().upper()
    if texto in ("", "FALTOU", "FALTA", "N/A", "-"):
        return 0.0
    try:
        nota = float(texto.replace(",", "."))
        return min(nota, 10.0)  # notas acima de 10 são ajustadas para 10
    except ValueError:
        return 0.0


def calcular_media_bimestre(nota: float, tf: float) -> float:
    """Média ponderada: nota peso 8 + TF peso 2."""
    return (nota * 8 + tf * 2) / 10


def calcular_situacao(media_final: float) -> str:
    return "APROVADO" if media_final >= 6.0 else "REPROVADO"


def processar_aluno(row: dict) -> dict:
    """Limpa os dados e calcula média final de um aluno."""
    nome = row.get("Nome", "").strip()
    ra = row.get("RA", "").strip()

    nota01 = limpar_nota(row.get("Nota01", ""))
    tf01 = limpar_nota(row.get("TF01", ""))
    nota02 = limpar_nota(row.get("Nota02", ""))
    tf02 = limpar_nota(row.get("TF02", ""))

    media_b1 = calcular_media_bimestre(nota01, tf01)
    media_b2 = calcular_media_bimestre(nota02, tf02)
    media_final = (media_b1 + media_b2) / 2
    situacao = calcular_situacao(media_final)

    return {
        "nome": nome,
        "ra": ra,
        "media_b1": round(media_b1, 2),
        "media_b2": round(media_b2, 2),
        "media_final": round(media_final, 2),
        "situacao": situacao,
    }


# ---------------------------------------------------------------------------
# 4. RETRY COM TENACITY — simula lançamento no portal
# ---------------------------------------------------------------------------


@retry(
    stop=stop_after_attempt(3),
    wait=wait_fixed(1),
    before=before_log(logger, logging.DEBUG),
    after=after_log(logger, logging.DEBUG),
    reraise=True,
)
def lancar_nota_no_portal(aluno: dict) -> None:
    """
    Simula o lançamento da nota de um aluno num portal web.
    Falha aleatoriamente com probabilidade de 50% para demonstrar o Retry.
    """
    if random.random() < 0.5:
        raise ConnectionError(
            f"Falha de rede ao lançar nota de '{aluno['nome']}' (RA: {aluno['ra']})"
        )
    logger.info(
        "✅ Nota lançada no portal | %-30s | RA: %-10s | Média: %.2f | %s",
        aluno["nome"],
        aluno["ra"],
        aluno["media_final"],
        aluno["situacao"],
    )


# ---------------------------------------------------------------------------
# 5. PRODUTOR
# ---------------------------------------------------------------------------


def produtor(fila: queue.Queue, sentinel: object) -> None:
    """Lê o CSV e enfileira os 10 primeiros alunos."""
    logger.info("Produtor iniciado. Lendo: %s", CSV_PATH)

    if not CSV_PATH.exists():
        logger.error("Arquivo CSV não encontrado: %s", CSV_PATH)
        fila.put(sentinel)
        return

    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter=";")
        for i, row in enumerate(reader):
            if i >= NUMERO_ALUNOS:
                break
            fila.put(dict(row))
            logger.debug("Produtor enfileirou aluno %d: %s", i + 1, row.get("Nome", "").strip())

    logger.info("Produtor concluiu. %d alunos enfileirados.", NUMERO_ALUNOS)
    fila.put(sentinel)  # sinaliza fim da fila


# ---------------------------------------------------------------------------
# 6. CONSUMIDOR (worker)
# ---------------------------------------------------------------------------


def consumidor(fila: queue.Queue, sentinel: object, resultados: list) -> None:
    """Retira alunos da fila, processa e tenta lançar no portal."""
    logger.info("Consumidor iniciado.")

    while True:
        item = fila.get()

        if item is sentinel:
            logger.info("Consumidor recebeu sinal de fim. Encerrando.")
            fila.task_done()
            break

        aluno = processar_aluno(item)
        logger.info(
            "Processado | %-30s | B1: %.2f | B2: %.2f | Final: %.2f | %s",
            aluno["nome"],
            aluno["media_b1"],
            aluno["media_b2"],
            aluno["media_final"],
            aluno["situacao"],
        )

        try:
            lancar_nota_no_portal(aluno)
        except ConnectionError as e:
            logger.error("❌ Todas as tentativas esgotadas para '%s': %s", aluno["nome"], e)

        resultados.append(aluno)
        fila.task_done()

    logger.info("Consumidor encerrado. %d alunos processados.", len(resultados))


# ---------------------------------------------------------------------------
# 7. ORQUESTRADOR PRINCIPAL
# ---------------------------------------------------------------------------


def main() -> None:
    logger.info("=" * 60)
    logger.info("Iniciando pipeline RPA — Lab 13")
    logger.info("=" * 60)

    fila: queue.Queue = queue.Queue()
    sentinel = object()  # token que sinaliza fim da fila
    resultados: list = []

    # Inicia produtor e consumidor em threads separadas
    t_produtor = threading.Thread(target=produtor, args=(fila, sentinel), name="Produtor")
    t_consumidor = threading.Thread(
        target=consumidor, args=(fila, sentinel, resultados), name="Consumidor"
    )

    t_produtor.start()
    t_consumidor.start()

    t_produtor.join()
    t_consumidor.join()

    # Resumo final
    logger.info("=" * 60)
    logger.info("RESUMO FINAL")
    logger.info("=" * 60)
    aprovados = sum(1 for a in resultados if a["situacao"] == "APROVADO")
    reprovados = len(resultados) - aprovados
    logger.info("Total processado : %d", len(resultados))
    logger.info("Aprovados        : %d", aprovados)
    logger.info("Reprovados       : %d", reprovados)
    logger.info("=" * 60)


if __name__ == "__main__":
    main()
