import csv
import logging
import os
import queue
import random
from logging.handlers import RotatingFileHandler

from tenacity import retry, stop_after_attempt, wait_fixed

PASTA_DO_SCRIPT = os.path.dirname(os.path.abspath(__file__))

# ---------- 1) LOG (o "diário" do robô) ----------
logger = logging.getLogger("rpa")
logger.setLevel(logging.INFO)

handler = RotatingFileHandler(
    os.path.join(PASTA_DO_SCRIPT, "app_rpa.log"),
    maxBytes=1024 * 1024,
    backupCount=3,
    encoding="utf-8",
)
formato = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
handler.setFormatter(formato)
logger.addHandler(handler)


# ---------- 2) LIMPAR UMA NOTA SUJA ----------
def limpar_nota(valor):
    valor = (valor or "").strip().replace(",", ".")
    # só aceita número (ex: 7.5); FALTOU, N/A, "-" e vazio viram 0
    if valor.replace(".", "", 1).isdigit():
        return float(valor)
    return 0.0


# ---------- 3) RETRY (tenta até 3 vezes) ----------
@retry(stop=stop_after_attempt(3), wait=wait_fixed(1), reraise=True)
def lancar_nota_portal(nome, media, situacao):
    if random.random() < 0.5:  # 50% de chance de "cair a internet"
        logger.warning("Falha de rede ao lançar %s, tentando de novo", nome)
        raise ConnectionError("Falha de rede simulada")
    logger.info("Lançado: %s | média %.2f | %s", nome, media, situacao)


# ---------- 4) PRODUTOR (coloca na fila) ----------
def produtor(fila, caminho_csv):
    contador = 0
    with open(caminho_csv, encoding="utf-8-sig") as arquivo:
        leitor = csv.reader(arquivo, delimiter=";")
        next(leitor)  # pula o cabeçalho
        for linha in leitor:
            if contador == 10:
                break
            if len(linha) < 6:  # linha quebrada, ignora
                continue
            fila.put(linha)
            contador += 1
    fila.put(None)  # sinal de "acabou a fila"
    logger.info("Produtor colocou %d alunos na fila", contador)


# ---------- 5) CONSUMIDOR (tira da fila e calcula) ----------
def consumidor(fila):
    while True:
        aluno = fila.get()
        if aluno is None:  # acabou a fila
            break

        # Colunas: Nome;RA;Nota01;TF01;Nota02;TF02
        nome = " ".join(aluno[0].split()).title()
        ra = aluno[1].strip()

        # prova vale 8 pts (nota x 0,8) + TF vale 2 pts (já vem de 0 a 2)
        media_b1 = limpar_nota(aluno[2]) * 0.8 + limpar_nota(aluno[3])
        media_b2 = limpar_nota(aluno[4]) * 0.8 + limpar_nota(aluno[5])
        media_final = (media_b1 + media_b2) / 2

        if media_final >= 6:
            situacao = "APROVADO"
        else:
            situacao = "REPROVADO"

        print(f"{nome:<28} {media_final:>5.2f}  {situacao}")

        try:
            lancar_nota_portal(f"{nome} (RA {ra})", media_final, situacao)
        except ConnectionError:
            logger.error("Desisti de lançar %s após 3 tentativas", nome)


# ---------- 6) MAIN ----------
if __name__ == "__main__":
    caminho = os.path.join(PASTA_DO_SCRIPT, "..", "AULA07", "notas_alunos.csv")

    fila = queue.Queue()
    produtor(fila, caminho)
    consumidor(fila)
