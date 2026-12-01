"""
Lab 13 - Arquitetura Orientada a Filas, Processamento Assíncrono e Resiliência.

Reaproveita o cenário do Lab 07 (Lançamento de Notas):
- Produtor: lê o CSV da AULA07 e coloca os 10 primeiros alunos numa queue.Queue.
- Consumidor: retira os alunos da fila, limpa os dados, calcula as médias
  e lança a nota no portal (simulado).
- Retry: o lançamento simula falha aleatória de rede e é repetido até 3 vezes
  com tenacity.
- Logs: RotatingFileHandler gravando em app_rpa.log (1 MB por arquivo).

Autor: Icaro de Senço - RA 1926102
"""

import csv
import logging
import queue
import random
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from tenacity import (
    RetryError,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_fixed,
)

# ---------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------
PASTA_AULA = Path(__file__).resolve().parent
ARQUIVO_CSV = PASTA_AULA.parent / "AULA07" / "notas_alunos.csv"
ARQUIVO_LOG = PASTA_AULA / "app_rpa.log"

QTD_ALUNOS = 10            # o produtor enfileira só os 10 primeiros
PESO_NOTA = 8
PESO_TF = 2
MEDIA_APROVACAO = 6.0
CHANCE_FALHA_REDE = 0.3    # 30% de chance de falha simulada em cada tentativa
MAX_TENTATIVAS = 3
FIM_DA_FILA = None         # sentinela que avisa o consumidor para parar


def configurar_logger():
    """Logger com RotatingFileHandler (app_rpa.log, 1 MB, 3 backups) + console."""
    logger = logging.getLogger("rpa_lab13")
    logger.setLevel(logging.INFO)
    if logger.handlers:
        return logger

    formato = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(threadName)-10s | %(message)s"
    )

    arquivo = RotatingFileHandler(
        ARQUIVO_LOG, maxBytes=1 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    arquivo.setFormatter(formato)
    logger.addHandler(arquivo)

    console = logging.StreamHandler()
    console.setFormatter(formato)
    logger.addHandler(console)
    return logger


logger = configurar_logger()


class FalhaDeRede(Exception):
    """Erro simulado de instabilidade de rede no portal."""


# ---------------------------------------------------------------------------
# Limpeza de dados
# ---------------------------------------------------------------------------
def limpar_texto(valor):
    """Remove espaços extras e normaliza para 'Nome Sobrenome'."""
    return " ".join((valor or "").split()).title()


def limpar_ra(valor):
    """Mantém só os dígitos do RA (remove 'RA', '-0', espaços e zeros à esquerda)."""
    texto = (valor or "").strip().upper().replace("RA", "")
    if texto.endswith("-0"):
        texto = texto[:-2]
    digitos = "".join(c for c in texto if c.isdigit()).lstrip("0")
    return digitos or "SEM RA"


def limpar_nota(valor):
    """Converte a nota para float. FALTOU, N/A, vazio ou fora de 0-10 viram 0."""
    texto = (valor or "").strip().replace(",", ".")
    try:
        nota = float(texto)
    except ValueError:
        return 0.0
    if nota < 0 or nota > 10:
        return 0.0
    return nota


def calcular_resultado(aluno):
    """Calcula as médias dos bimestres, a média final e a situação."""
    media_1 = (limpar_nota(aluno["Nota01"]) * PESO_NOTA
               + limpar_nota(aluno["TF01"]) * PESO_TF) / (PESO_NOTA + PESO_TF)
    media_2 = (limpar_nota(aluno["Nota02"]) * PESO_NOTA
               + limpar_nota(aluno["TF02"]) * PESO_TF) / (PESO_NOTA + PESO_TF)
    media_final = (media_1 + media_2) / 2
    situacao = "APROVADO" if media_final >= MEDIA_APROVACAO else "REPROVADO"
    return {
        "nome": limpar_texto(aluno["Nome"]),
        "ra": limpar_ra(aluno["RA"]),
        "media_1": round(media_1, 2),
        "media_2": round(media_2, 2),
        "media_final": round(media_final, 2),
        "situacao": situacao,
    }


# ---------------------------------------------------------------------------
# Lançamento no portal (simulado) com Retry
# ---------------------------------------------------------------------------
@retry(
    stop=stop_after_attempt(MAX_TENTATIVAS),
    wait=wait_fixed(0.5),
    retry=retry_if_exception_type(FalhaDeRede),
)
def lancar_nota_portal(resultado):
    """Simula o envio da nota ao portal, com falha aleatória de rede."""
    if random.random() < CHANCE_FALHA_REDE:
        logger.warning("Falha de rede ao lançar %s. Tentando de novo...",
                       resultado["nome"])
        raise FalhaDeRede("Portal não respondeu")
    logger.info("Lançado: %s (RA %s) | M1=%.2f M2=%.2f Final=%.2f -> %s",
                resultado["nome"], resultado["ra"], resultado["media_1"],
                resultado["media_2"], resultado["media_final"], resultado["situacao"])
    return True


# ---------------------------------------------------------------------------
# Produtor e Consumidor
# ---------------------------------------------------------------------------
def produtor(fila, caminho_csv=ARQUIVO_CSV, quantidade=QTD_ALUNOS):
    """Lê o CSV e coloca os primeiros alunos na fila."""
    logger.info("Produtor: lendo %s", caminho_csv)
    with open(caminho_csv, encoding="utf-8-sig", newline="") as arquivo:
        leitor = csv.DictReader(arquivo, delimiter=";")
        for indice, linha in enumerate(leitor):
            if indice >= quantidade:
                break
            fila.put(linha)
            logger.info("Produtor: enfileirado %s", limpar_texto(linha["Nome"]))
    fila.put(FIM_DA_FILA)
    logger.info("Produtor: %d alunos enfileirados.", quantidade)


def consumidor(fila, resultados, falhas):
    """Retira alunos da fila, calcula a média e lança no portal."""
    while True:
        aluno = fila.get()
        if aluno is FIM_DA_FILA:
            fila.task_done()
            break
        resultado = calcular_resultado(aluno)
        try:
            lancar_nota_portal(resultado)
            resultados.append(resultado)
        except RetryError:
            logger.error("Não foi possível lançar %s após %d tentativas.",
                         resultado["nome"], MAX_TENTATIVAS)
            falhas.append(resultado)
        finally:
            fila.task_done()


def main():
    logger.info("=== Início do robô (Lab 13) ===")
    fila = queue.Queue()
    resultados, falhas = [], []

    t_produtor = threading.Thread(target=produtor, args=(fila,), name="Produtor")
    t_consumidor = threading.Thread(target=consumidor, args=(fila, resultados, falhas),
                                    name="Consumidor")
    t_produtor.start()
    t_consumidor.start()
    t_produtor.join()
    t_consumidor.join()

    aprovados = sum(1 for r in resultados if r["situacao"] == "APROVADO")
    logger.info("Resumo: %d lançados (%d aprovados, %d reprovados), %d falhas.",
                len(resultados), aprovados, len(resultados) - aprovados, len(falhas))
    logger.info("=== Fim do robô ===")
    return resultados, falhas


if __name__ == "__main__":
    main()
