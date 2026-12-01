import csv
import logging
from logging.handlers import RotatingFileHandler
import queue
import random
from tenacity import retry, stop_after_attempt


logger = logging.getLogger("bot_faturamento")
logger.setLevel(logging.INFO)

handler_arquivo = RotatingFileHandler(
    "app_rpa.log",
    maxBytes=1024 * 1024,
    backupCount=3,
    encoding="utf-8",
)
formato = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
handler_arquivo.setFormatter(formato)
logger.addHandler(handler_arquivo)

handler_console = logging.StreamHandler()
handler_console.setFormatter(formato)
logger.addHandler(handler_console)
def limpar_nota(valor):
    if valor is None:
        return 0.0
    texto = str(valor).strip().replace(",", ".")
    if texto == "" or texto.upper() in ("FALTOU", "N/A"):
        return 0.0
    try:
        return float(texto)
    except ValueError:
        return 0.0


def produzir_alunos(fila, caminho_csv):
    with open(caminho_csv, mode="r", encoding="utf-8", newline="") as arquivo:
        leitor = csv.DictReader(arquivo, delimiter=";")
        contador = 0
        for linha in leitor:
            if contador >= 10:
                break
        fila.put(linha)
        contador += 1
    logger.info("Produtor finalizou: %d alunos adicionados na fila.", contador)

@retry(stop=stop_after_attempt(3))
def lancar_nota_portal(nome, media_final, status):
    if random.random() < 0.35:
        logger.warning("Instabilidade de rede ao enviar nota de %s. Tentando novamente...", nome)
        raise ConnectionError("Falha temporaria de comunicacao com o portal")
    logger.info("Nota enviada: %s | Media Final: %.2f | %s", nome, media_final, status)


def consumir_alunos(fila):
    while True:
        try:
            aluno = fila.get(timeout=1)
        except queue.Empty:
            break

        try:
            nome = str(aluno.get("Nome", "")).strip()
            nota1 = limpar_nota(aluno.get("Nota01"))
            tf1 = limpar_nota(aluno.get("TF01"))
            nota2 = limpar_nota(aluno.get("Nota02"))
            tf2 = limpar_nota(aluno.get("TF02"))

            media_bim1 = (nota1 * 0.8) + (tf1 * 0.2)
            media_bim2 = (nota2 * 0.8) + (tf2 * 0.2)
            media_final = (media_bim1 + media_bim2) / 2
            status = "APROVADO" if media_final >= 6 else "REPROVADO"

            try:
                lancar_nota_portal(nome, media_final, status)
            except Exception as erro:
                logger.error("Falha definitiva apos tentativas para %s: %s", nome, erro)
        finally:
            fila.task_done()
if __name__ == "__main__":
    fila_alunos = queue.Queue()
    produzir_alunos(fila_alunos, "AULA07/notas_alunos.csv")
    consumir_alunos(fila_alunos)
    fila_alunos.join()
    logger.info("Processamento do Lab 13 concluido.")