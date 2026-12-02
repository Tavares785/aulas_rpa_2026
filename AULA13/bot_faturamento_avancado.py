
import asyncio
import csv
import logging
import random
import queue

from pathlib import Path
from logging.handlers import RotatingFileHandler

from tenacity import (
    retry,
    stop_after_attempt,
    wait_fixed,
    retry_if_exception_type,
)


# Caminhos dos arquivos.
PASTA_ATUAL = Path(__file__).resolve().parent
ARQUIVO_CSV = PASTA_ATUAL.parent / "AULA07" / "notas_alunos.csv"
ARQUIVO_LOG = PASTA_ATUAL / "app_rpa.log"

# Configuração da fila de alunos.
fila_alunos = queue.Queue()

# Configuração do sistema de logs.
logger = logging.getLogger("RPA")
logger.setLevel(logging.INFO)

handler = RotatingFileHandler(
    ARQUIVO_LOG,
    maxBytes=1 * 1024 * 1024,
    backupCount=3,
    encoding="utf-8",
)

formato = logging.Formatter(
    "%(asctime)s - %(levelname)s - %(message)s"
)

handler.setFormatter(formato)
logger.addHandler(handler)


def limpar_nota(valor):
    """Limpa e converte as notas para números."""

    if not valor or not valor.strip():
        return 0.0

    valor = valor.strip().replace(",", ".")

    try:
        return float(valor)
    except ValueError:
        return 0.0


def calcular_media(nota, trabalho):
    """Calcula a média ponderada do bimestre."""

    return (nota * 8 + trabalho * 2) / 10


def produtor():
    """Lê os 10 primeiros alunos do CSV e adiciona à fila."""

    logger.info("Produtor iniciado.")

    with open(ARQUIVO_CSV, mode="r", encoding="utf-8-sig", newline="") as arquivo:
        leitor = csv.DictReader(arquivo, delimiter=";")

        for aluno in leitor:
            if fila_alunos.qsize() >= 10:
                break

            fila_alunos.put(aluno)

            logger.info(
                "Aluno adicionado à fila: %s",
                aluno.get("Nome", "").strip()
            )

    logger.info(
        "Produtor finalizado. Alunos na fila: %s",
        fila_alunos.qsize()
    )


@retry(
    stop=stop_after_attempt(3),
    wait=wait_fixed(1),
    retry=retry_if_exception_type(ConnectionError),
    reraise=True,
)
async def lancar_nota_portal(aluno, media_final):
    """Simula o lançamento da nota no portal com tentativas."""

    logger.info(
        "Tentando lançar nota do aluno: %s",
        aluno.get("Nome", "").strip()
    )

    # Simula uma falha aleatória de rede.
    if random.random() < 0.3:
        logger.warning(
            "Falha de rede ao lançar nota de %s.",
            aluno.get("Nome", "").strip()
        )
        raise ConnectionError("Falha simulada de conexão.")

    # Simula o tempo de resposta do portal.
    await asyncio.sleep(0.5)

    logger.info(
        "Nota lançada com sucesso para %s. Média: %.2f",
        aluno.get("Nome", "").strip(),
        media_final
    )

    return True


async def consumidor(numero):
    """Retira alunos da fila, calcula médias e processa resultados."""

    logger.info("Consumidor %s iniciado.", numero)

    while True:
        try:
            aluno = fila_alunos.get_nowait()
        except queue.Empty:
            break

        try:
            if aluno is None:
                break

            nome = aluno.get("Nome", "").strip()

            nota01 = limpar_nota(aluno.get("Nota01", ""))
            tf01 = limpar_nota(aluno.get("TF01", ""))
            nota02 = limpar_nota(aluno.get("Nota02", ""))
            tf02 = limpar_nota(aluno.get("TF02", ""))

            media01 = calcular_media(nota01, tf01)
            media02 = calcular_media(nota02, tf02)

            media_final = (media01 + media02) / 2

            situacao = (
                "APROVADO" if media_final >= 6 else "REPROVADO"
            )

            print("\n------------------------------")
            print(f"Aluno: {nome}")
            print(f"Média do 1º bimestre: {media01:.2f}")
            print(f"Média do 2º bimestre: {media02:.2f}")
            print(f"Média final: {media_final:.2f}")
            print(f"Situação: {situacao}")
            print("------------------------------")

            logger.info(
                "Aluno: %s | Média final: %.2f | Situação: %s",
                nome,
                media_final,
                situacao
            )

            try:
                await lancar_nota_portal(aluno, media_final)
            except ConnectionError as erro:
                logger.error(
                    "Não foi possível lançar a nota de %s após 3 tentativas: %s",
                    nome,
                    erro
                )

        finally:
            fila_alunos.task_done()

    logger.info("Consumidor %s finalizado.", numero)


async def main():
    """Coordena o produtor e os consumidores."""

    print("Iniciando o processamento dos alunos...\n")
    logger.info("Iniciando o sistema RPA.")

    produtor()

    # Cria dois consumidores para processar a fila.
    await asyncio.gather(
        consumidor(1),
        consumidor(2)
    )

    print("\nProcessamento finalizado!")
    logger.info("Processamento finalizado.")


if __name__ == "__main__":
    asyncio.run(main())
