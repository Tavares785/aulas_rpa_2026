import csv
import queue
import threading
import logging
import random
import asyncio

from tenacity import retry, stop_after_attempt, wait_fixed
from logging.handlers import RotatingFileHandler

# ==========================
# CONFIGURAÇÃO DOS LOGS
# ==========================

handler = RotatingFileHandler(
    "app_rpa.log",
    maxBytes=1024 * 1024,
    backupCount=3,
    encoding="utf-8"
)

logging.basicConfig(
    handlers=[handler],
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

# ==========================
# FILA
# ==========================

fila_alunos = queue.Queue()

# ==========================
# LIMPEZA DE DADOS
# ==========================

def limpar_nota(valor):
    try:
        valor = str(valor).strip()

        if valor.upper() in ["FALTOU", "N/A", ""]:
            return 0.0

        valor = valor.replace(",", ".")

        return float(valor)

    except:
        return 0.0

# ==========================
# PRODUTOR
# ==========================

def produtor():

    with open(
        "AULA07/notas_alunos.csv",
        encoding="utf-8"
    ) as arquivo:

        leitor = csv.DictReader(
            arquivo,
            delimiter=";"
        )

        contador = 0

        for aluno in leitor:

            fila_alunos.put(aluno)

            logging.info(
                f"Aluno adicionado à fila: {aluno['Nome']}"
            )

            contador += 1

            if contador >= 10:
                break

# ==========================
# CÁLCULO DAS MÉDIAS
# ==========================

def calcular_media(aluno):

    nota1 = limpar_nota(aluno["Nota01"])
    tf1 = limpar_nota(aluno["TF01"])

    nota2 = limpar_nota(aluno["Nota02"])
    tf2 = limpar_nota(aluno["TF02"])

    media_b1 = (nota1 * 8 + tf1 * 2) / 10
    media_b2 = (nota2 * 8 + tf2 * 2) / 10

    media_final = (media_b1 + media_b2) / 2

    situacao = (
        "APROVADO"
        if media_final >= 6
        else "REPROVADO"
    )

    return media_final, situacao

# ==========================
# SIMULAÇÃO DE REDE
# ==========================

def simular_falha_rede():

    if random.random() < 0.3:
        raise Exception(
            "Falha de conexão com o portal"
        )

# ==========================
# RETRY COM TENACITY
# ==========================

@retry(
    stop=stop_after_attempt(3),
    wait=wait_fixed(2)
)
def lancar_nota(nome, media, situacao):

    simular_falha_rede()

    print(
        f"{nome.strip()} -> "
        f"Média: {media:.2f} -> "
        f"{situacao}"
    )

    logging.info(
        f"Lançamento realizado para {nome}"
    )

# ==========================
# CONSUMIDOR
# ==========================

def consumidor():

    while not fila_alunos.empty():

        aluno = fila_alunos.get()

        try:

            media, situacao = calcular_media(aluno)

            lancar_nota(
                aluno["Nome"],
                media,
                situacao
            )

            logging.info(
                f"{aluno['Nome']} processado com sucesso"
            )

        except Exception as erro:

            logging.error(
                f"Erro ao processar {aluno['Nome']}: {erro}"
            )

        finally:

            fila_alunos.task_done()

# ==========================
# MONITOR ASSÍNCRONO
# ==========================

async def monitor():

    while not fila_alunos.empty():

        print(
            f"Itens pendentes na fila: "
            f"{fila_alunos.qsize()}"
        )

        await asyncio.sleep(1)

# ==========================
# MAIN
# ==========================

async def main():

    produtor()

    worker = threading.Thread(
        target=consumidor
    )

    worker.start()

    await monitor()

    worker.join()

    print("\nProcessamento concluído!")

if __name__ == "__main__":
    asyncio.run(main())