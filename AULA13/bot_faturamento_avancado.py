import csv
import os
import queue
import random
import logging
import threading

from pathlib import Path
from logging.handlers import RotatingFileHandler

from tenacity import (
    retry,
    stop_after_attempt,
    wait_fixed,
    retry_if_exception_type,
    before_sleep_log
)



# 1. CONFIGURAÇÕES


BASE_DIR = Path(__file__).resolve().parent

CAMINHO_CSV = (
    BASE_DIR.parent / "AULA07" / "notas_alunos.csv"
)

fila_alunos = queue.Queue()

TOTAL_ALUNOS = 10
TOTAL_WORKERS = 3



# 2. CONFIGURAÇÃO DE LOGGING


BASE_DIR = Path(__file__).resolve().parent

# Garante que a pasta exista
BASE_DIR.mkdir(parents=True, exist_ok=True)

# Caminho do arquivo de log
CAMINHO_LOG = BASE_DIR / "app_rpa.log"

logger = logging.getLogger("BotRPA")
logger.setLevel(logging.INFO)

logger.handlers.clear()

formato = logging.Formatter(
    "%(asctime)s | %(levelname)s | %(message)s"
)

arquivo_log = RotatingFileHandler(
    CAMINHO_LOG,
    maxBytes=1024 * 1024,
    backupCount=5,
    encoding="utf-8"
)

arquivo_log.setFormatter(formato)

console = logging.StreamHandler()
console.setFormatter(formato)

logger.addHandler(arquivo_log)
logger.addHandler(console)

logger.info("Sistema de logging iniciado!")



# 3. LIMPEZA DOS DADOS


def limpar_nota(valor):
    """
    Converte notas para números.
    Valores inválidos são considerados zero.
    """

    if valor is None:
        return 0.0

    valor = str(valor).strip()

    if valor.upper() in [
        "", "FALTOU", "N/A", "NA", "NULL", "NONE"
    ]:
        return 0.0

    try:
        valor = valor.replace(",", ".")
        return float(valor)

    except ValueError:
        logger.warning(
            f"Valor inválido encontrado: {valor}. "
            "Considerando zero."
        )
        return 0.0



# 4. CÁLCULO DAS MÉDIAS


def calcular_media_bimestre(nota, tf):
    """
    Calcula a média ponderada:
    Nota = peso 8
    TF = peso 2
    """

    nota = limpar_nota(nota)
    tf = limpar_nota(tf)

    media = (nota * 8 + tf * 2) / 10

    return media


def processar_aluno(aluno):
    """
    Limpa os dados e calcula as médias do aluno.
    """

    nome = aluno.get("Nome", "").strip()

    nota1 = aluno.get("Nota1", "")
    tf1 = aluno.get("TF1", "")

    nota2 = aluno.get("Nota2", "")
    tf2 = aluno.get("TF2", "")

    # Médias dos bimestres
    media_b1 = calcular_media_bimestre(
        nota1, tf1
    )

    media_b2 = calcular_media_bimestre(
        nota2, tf2
    )

    # Média final
    media_final = (media_b1 + media_b2) / 2

    # Situação do aluno
    situacao = (
        "APROVADO"
        if media_final >= 6
        else "REPROVADO"
    )

    resultado = {
        "nome": nome,
        "media_b1": media_b1,
        "media_b2": media_b2,
        "media_final": media_final,
        "situacao": situacao
    }

    return resultado



# 5. SIMULAÇÃO DE LANÇAMENTO NO PORTAL


@retry(
    retry=retry_if_exception_type(ConnectionError),
    stop=stop_after_attempt(3),
    wait=wait_fixed(1),
    before_sleep=before_sleep_log(
        logger, logging.WARNING
    ),
    reraise=True
)
def lancar_nota_portal(resultado):
    """
    Simula o lançamento de notas no portal.
    Simula falhas aleatórias de rede.
    """

    logger.info(
        f"Tentando lançar nota de "
        f"{resultado['nome']} no portal."
    )

    # Simulação de falha de rede
    if random.random() < 0.4:
        raise ConnectionError(
            "Falha simulada de conexão com o portal."
        )

    logger.info(
        f"Nota lançada com sucesso: "
        f"{resultado['nome']} | "
        f"Média: {resultado['media_final']:.2f} | "
        f"Situação: {resultado['situacao']}"
    )

    return True



# 6. PRODUTOR


def produtor():
    """
    Lê os 10 primeiros alunos do CSV
    e adiciona os registros na fila.
    """

    logger.info("Produtor iniciado.")

    try:
        with open(
            CAMINHO_CSV,
            mode="r",
            encoding="utf-8-sig",
            newline=""
        ) as arquivo:

            leitor = csv.DictReader(
                arquivo,
                delimiter=";"
            )

            for quantidade, aluno in enumerate(
                leitor, start=1
            ):

                if quantidade > TOTAL_ALUNOS:
                    break

                fila_alunos.put(aluno)

                logger.info(
                    f"Aluno adicionado à fila: "
                    f"{aluno.get('Nome', '').strip()}"
                )

    except FileNotFoundError:
        logger.exception(
            f"Arquivo CSV não encontrado: {CAMINHO_CSV}"
        )
        raise

    except Exception:
        logger.exception("Erro durante a leitura do CSV.")
        raise

    finally:
        # Envia um sinal de encerramento para cada worker
        for _ in range(TOTAL_WORKERS):
            fila_alunos.put(None)

        logger.info("Produtor finalizado.")



# 7. CONSUMIDOR / WORKER


def consumidor():
    """
    Retira alunos da fila, processa as notas
    e tenta realizar o lançamento no portal.
    """

    logger.info("Worker iniciado.")

    while True:

        aluno = fila_alunos.get()

        try:

            # Sinal de encerramento
            if aluno is None:
                logger.info(
                    "Worker recebeu sinal de encerramento."
                )
                break

            nome = aluno.get("Nome", "").strip()

            logger.info(
                f"Processando aluno: {nome}"
            )

            # Processamento das notas
            resultado = processar_aluno(aluno)

            logger.info(
                f"Resultado: {resultado}"
            )

            # Lançamento com retry
            try:
                lancar_nota_portal(resultado)

            except ConnectionError:
                logger.exception(
                    f"Falha definitiva ao lançar "
                    f"a nota de {nome} após 3 tentativas."
                )

        except Exception:
            logger.exception(
                "Erro inesperado no processamento do aluno."
            )

        finally:
            fila_alunos.task_done()

    logger.info("Worker finalizado.")



# 8. EXECUÇÃO PRINCIPAL


def main():

    logger.info("=" * 50)
    logger.info("INICIANDO BOT DE FATURAMENTO AVANÇADO")
    logger.info("=" * 50)

    # Criação dos consumidores
    workers = []

    for numero in range(TOTAL_WORKERS):

        worker = threading.Thread(
            target=consumidor,
            name=f"Worker-{numero + 1}"
        )

        workers.append(worker)

        worker.start()

    # Execução do produtor
    try:
        produtor()

    except Exception:
        logger.exception(
            "Não foi possível executar o produtor."
        )

    # Aguarda o processamento de todas as tarefas
    fila_alunos.join()

    # Aguarda os workers terminarem
    for worker in workers:
        worker.join()

    logger.info("=" * 50)
    logger.info("PROCESSAMENTO FINALIZADO")
    logger.info("=" * 50)


if __name__ == "__main__":
    main()