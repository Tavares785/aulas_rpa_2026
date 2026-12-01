import logging
import csv
import queue
import random
import asyncio
import unicodedata
import math
from pathlib import Path
from logging.handlers import RotatingFileHandler
from tenacity import retry, stop_after_attempt, wait_fixed
from tenacity import retry_if_exception_type, before_sleep_log


BASE_DIR = Path(__file__).resolve().parent
REPO_DIR = BASE_DIR.parent
CAMINHO_CSV = REPO_DIR / "AULA07" / "notas_alunos.csv"
ARQUIVO_LOG = BASE_DIR / "app_rpa.log"

logger = logging.getLogger("RPA")
logger.setLevel(logging.INFO)

if not logger.handlers:
    handler = RotatingFileHandler(
        ARQUIVO_LOG,
        maxBytes=1_000_000,
        backupCount=5,
        encoding="utf-8"
    )
    formatter = logging.Formatter(
        "%(asctime)s - %(levelname)s - %(message)s"
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)


def normalizar_nome_coluna(nome):
    nome = unicodedata.normalize("NFKD", nome)
    nome = "".join(
        caractere for caractere in nome
        if not unicodedata.combining(caractere)
    )
    return "".join(
        caractere.lower()
        for caractere in nome
        if caractere.isalnum()
    )


def limpar_texto(valor):
    if valor is None:
        return ""
    return " ".join(str(valor).split())


def obter_valor(aluno, *nomes):
    dados = {
        normalizar_nome_coluna(chave): valor
        for chave, valor in aluno.items()
        if chave is not None
    }
    for nome in nomes:
        chave = normalizar_nome_coluna(nome)
        if chave in dados:
            return dados[chave]
    return ""


def limpar_nota(valor):
    if valor is None:
        return 0.0
    valor = str(valor).strip().upper()
    if valor in ("", "FALTOU", "FALTA", "N/A", "NONE"):
        return 0.0
    try:
        valor = valor.replace(",", ".")
        nota = float(valor)
        if not math.isfinite(nota) or not 0 <= nota <= 10:
            return 0.0
        return nota
    except ValueError:
        return 0.0


def calcular_medias(aluno):
    nota1 = limpar_nota(
        obter_valor(aluno, "Nota 1", "Nota01")
    )
    tf1 = limpar_nota(
        obter_valor(aluno, "TF 1", "TF01")
    )
    nota2 = limpar_nota(
        obter_valor(aluno, "Nota 2", "Nota02")
    )
    tf2 = limpar_nota(
        obter_valor(aluno, "TF 2", "TF02")
    )
    media1 = (nota1 * 8 + tf1 * 2) / 10
    media2 = (nota2 * 8 + tf2 * 2) / 10
    media_final = (media1 + media2) / 2
    situacao = (
        "APROVADO"
        if media_final >= 6
        else "REPROVADO"
    )
    return media1, media2, media_final, situacao


@retry(
    stop=stop_after_attempt(3),
    wait=wait_fixed(1),
    retry=retry_if_exception_type(ConnectionError),
    before_sleep=before_sleep_log(logger, logging.WARNING),
    reraise=True
)
def lancar_nota_portal(nome, media_final, situacao):
    logger.info(f"Tentando lançar nota de {nome}...")
    if random.random() < 0.3:
        raise ConnectionError("Falha de conexão com o portal.")
    logger.info(
        f"Nota lançada com sucesso: {nome} | "
        f"Média: {media_final:.2f} | {situacao}"
    )


def produtor(fila):
    logger.info("Produtor iniciado.")
    try:
        with open(
            CAMINHO_CSV,
            mode="r",
            encoding="utf-8-sig",
            newline=""
        ) as arquivo:
            leitor = csv.DictReader(arquivo, delimiter=";")
            for i, aluno in enumerate(leitor):
                if i >= 10:
                    break
                fila.put(aluno)
                nome = limpar_texto(
                    obter_valor(aluno, "Nome")
                )
                logger.info(
                    f"Aluno adicionado à fila: {nome}"
                )
        logger.info("Produtor finalizou a leitura do CSV.")
    except Exception:
        logger.exception(
            "Erro durante a leitura do CSV."
        )
    finally:
        fila.put(None)


def consumidor(fila):
    logger.info("Consumidor iniciado.")
    while True:
        aluno = fila.get()
        try:
            if aluno is None:
                break
            nome = limpar_texto(
                obter_valor(aluno, "Nome")
            )
            ra = limpar_texto(
                obter_valor(aluno, "RA")
            )
            if not ra:
                logger.warning(
                    f"Aluno {nome} está sem RA no CSV."
                )
            media1, media2, media_final, situacao = (
                calcular_medias(aluno)
            )
            logger.info(
                f"Aluno: {nome} | RA: {ra} | "
                f"Média 1: {media1:.2f} | "
                f"Média 2: {media2:.2f} | "
                f"Média final: {media_final:.2f} | "
                f"Situação: {situacao}"
            )
            try:
                lancar_nota_portal(
                    nome,
                    media_final,
                    situacao
                )
            except ConnectionError:
                logger.exception(
                    f"Falha definitiva ao lançar nota de {nome}."
                )
        except Exception:
            logger.exception(
                "Erro ao processar aluno."
            )
        finally:
            fila.task_done()
    logger.info("Consumidor finalizou o processamento.")


async def main():
    logger.info(
        "Iniciando robô de faturamento avançado."
    )
    fila_alunos = queue.Queue()
    await asyncio.gather(
        asyncio.to_thread(produtor, fila_alunos),
        asyncio.to_thread(consumidor, fila_alunos)
    )
    logger.info("Processamento finalizado.")
    print("Processamento dos alunos concluído!")
    print(f"Confira os resultados no arquivo: {ARQUIVO_LOG}")


if __name__ == "__main__":
    asyncio.run(main())
