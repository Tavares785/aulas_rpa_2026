import csv
import logging
import os
import queue
import random
import threading
from logging.handlers import RotatingFileHandler

from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_fixed,
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAMINHO_CSV = os.path.join(BASE_DIR, "AULA07", "notas_alunos.csv")
CAMINHO_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app_rpa.log")


def configurar_logger():
    """Configura o logging corporativo com RotatingFileHandler (limite de 1MB)."""
    logger = logging.getLogger("bot_rpa_aula13")
    logger.setLevel(logging.INFO)

    if not logger.handlers:
        formato = logging.Formatter(
            "%(asctime)s [%(levelname)s] [%(threadName)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

        file_handler = RotatingFileHandler(
            CAMINHO_LOG,
            maxBytes=1_048_576,  # 1 MB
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


def limpar_nota(valor):
    """Converte strings sujas (vírgula decimal, espaços, FALTOU, N/A, vazio) em float."""
    if valor is None:
        return 0.0

    texto = str(valor).strip().upper().replace(",", ".")
    if texto in {"", "FALTOU", "N/A", "NA", "NONE", "-"}:
        return 0.0

    try:
        nota = float(texto)
        return max(0.0, min(10.0, nota))
    except ValueError:
        return 0.0


def extrair_dados_aluno(registro):
    """Extrai nome e as 4 notas (B1: nota + TF, B2: nota + TF) independente do nome da coluna."""
    chaves = list(registro.keys())
    valores = [registro[k] for k in chaves]

    nome = str(valores[0]).strip() if valores else "Aluno Desconhecido"

    # Mapeamento flexível caso o CSV tenha colunas extras (ex: RA, Nome, N1, TF1, N2, TF2)
    notas_brutas = []
    for chave, valor in registro.items():
        chave_limpa = chave.strip().lower()
        if any(tag in chave_limpa for tag in ("nota", "n1", "n2", "tf", "b1", "b2", "prova")):
            notas_brutas.append(limpar_nota(valor))

    # Fallback posicional caso os cabeçalhos tenham outros nomes
    if len(notas_brutas) < 4:
        candidatos = valores[2:] if len(valores) >= 6 else valores[1:]
        notas_brutas = [limpar_nota(v) for v in candidatos[:4]]

    while len(notas_brutas) < 4:
        notas_brutas.append(0.0)

    n1, tf1, n2, tf2 = notas_brutas[:4]
    return nome, n1, tf1, n2, tf2


def calcular_resultado(n1, tf1, n2, tf2):
    """Calcula médias bimestrais (nota peso 8 + TF peso 2), média final e status."""
    media_b1 = (n1 * 8.0 + tf1 * 2.0) / 10.0
    media_b2 = (n2 * 8.0 + tf2 * 2.0) / 10.0
    media_final = (media_b1 + media_b2) / 2.0
    status = "APROVADO" if media_final >= 6.0 else "REPROVADO"
    return round(media_b1, 2), round(media_b2, 2), round(media_final, 2), status


@retry(
    stop=stop_after_attempt(3),
    wait=wait_fixed(1),
    retry=retry_if_exception_type(ConnectionError),
    before_sleep=before_sleep_log(logger, logging.WARNING),
    reraise=True,
)
def lancar_nota_portal(nome, media_final, status):
    """Simula o envio das notas para o portal com falha aleatória de rede e até 3 tentativas."""
    if random.random() < 0.4:
        raise ConnectionError(f"Timeout de rede ao lançar nota de {nome} no portal.")

    logger.info(
        f"Lançamento concluído no portal -> Aluno: {nome} | "
        f"Média Final: {media_final:.2f} | Status: {status}"
    )


def produtor(fila, caminho_csv=CAMINHO_CSV, limite=10):
    """Lê o CSV da AULA07 e enfileira os 10 primeiros alunos."""
    logger.info(f"Produtor iniciando leitura do arquivo: {caminho_csv}")
    try:
        with open(caminho_csv, mode="r", encoding="utf-8-sig") as arquivo:
            leitor = csv.DictReader(arquivo, delimiter=";")
            for indice, linha in enumerate(leitor):
                if indice >= limite:
                    break
                fila.put(linha)
                logger.info(f"Produtor enfileirou registro #{indice + 1}: {linha}")
    except FileNotFoundError:
        logger.error(f"Arquivo CSV não encontrado em: {caminho_csv}")
    finally:
        fila.put(None)  # Sentinela de encerramento para o consumidor
        logger.info("Produtor finalizou o envio dos registros para a fila.")


def consumidor(fila):
    """Retira alunos da fila, limpa notas, calcula médias e lança no portal com retry."""
    logger.info("Consumidor iniciado e aguardando itens na fila...")
    while True:
        registro = fila.get()
        if registro is None:
            fila.task_done()
            logger.info("Consumidor recebeu sinal de encerramento.")
            break

        try:
            nome, n1, tf1, n2, tf2 = extrair_dados_aluno(registro)
            media_b1, media_b2, media_final, status = calcular_resultado(n1, tf1, n2, tf2)
            logger.info(
                f"Processado -> {nome} | B1: {media_b1:.2f} | B2: {media_b2:.2f} | "
                f"Final: {media_final:.2f} ({status})"
            )
            lancar_nota_portal(nome, media_final, status)
        except ConnectionError as erro:
            logger.error(f"Falha definitiva após 3 tentativas para {registro}: {erro}")
        except Exception as erro:
            logger.exception(f"Erro inesperado ao processar registro {registro}: {erro}")
        finally:
            fila.task_done()


def main():
    fila_alunos = queue.Queue()

    thread_produtor = threading.Thread(
        target=produtor,
        args=(fila_alunos,),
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

    logger.info("Pipeline Produtor-Consumidor finalizado com sucesso.")


if __name__ == "__main__":
    main()

