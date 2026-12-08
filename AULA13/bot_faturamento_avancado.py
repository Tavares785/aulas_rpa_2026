"""
Lab 13 - Arquitetura Orientada a Filas, Processamento Assincrono e Resiliencia
Aluna: Joyce Nascimento de Carvalho - RA 6326057

Cenario: reaproveita o Lab 07 (Lancamento de Notas). Em vez de digitar nota a
nota com pyautogui, o robo trabalha com uma FILA de alunos:

  - Produtor  : le o CSV da AULA07 e coloca os 10 primeiros alunos na fila.
  - Consumidor: worker que retira cada aluno da fila, limpa os dados, calcula
                as medias e lanca o resultado no "portal" (simulado).
  - Retry     : o lancamento no portal falha aleatoriamente (simulando
                instabilidade de rede) e e re-tentado ate 3 vezes (tenacity).
  - Logs      : tudo e registrado em app_rpa.log com RotatingFileHandler
                (limite de 1MB por arquivo).

Regra de calculo:
  media do bimestre = (nota * 8 + TF * 2) / 10
  media final       = (media bimestre 1 + media bimestre 2) / 2
  APROVADO se media final >= 6, senao REPROVADO.
  Valores invalidos (FALTOU, N/A, vazio etc.) contam como 0.
"""
import csv
import logging
import queue
import random
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_fixed,
)

# ---------------------------------------------------------------------------
# Configuracoes
# ---------------------------------------------------------------------------
CAMINHO_CSV = Path(__file__).resolve().parent.parent / "AULA07" / "notas_alunos.csv"
ARQUIVO_LOG = "app_rpa.log"
TAMANHO_MAXIMO_LOG = 1 * 1024 * 1024  # 1MB por arquivo de log
QUANTIDADE_ALUNOS = 10
MAX_TENTATIVAS = 3
CHANCE_FALHA_REDE = 0.3  # 30% de chance de a "rede" falhar em cada tentativa
PESO_NOTA = 8
PESO_TF = 2
MEDIA_APROVACAO = 6

# ---------------------------------------------------------------------------
# Logging com RotatingFileHandler
# ---------------------------------------------------------------------------
logger = logging.getLogger("bot_faturamento_avancado")
logger.setLevel(logging.INFO)

formato = logging.Formatter("%(asctime)s | %(levelname)s | %(threadName)s | %(message)s")

handler_arquivo = RotatingFileHandler(
    ARQUIVO_LOG,
    maxBytes=TAMANHO_MAXIMO_LOG,
    backupCount=3,
    encoding="utf-8",
)
handler_arquivo.setFormatter(formato)

handler_console = logging.StreamHandler()
handler_console.setFormatter(formato)

logger.addHandler(handler_arquivo)
logger.addHandler(handler_console)


# ---------------------------------------------------------------------------
# Limpeza de dados
# ---------------------------------------------------------------------------
def limpar_nota(valor):
    """Converte o texto da nota em float. Valores invalidos viram 0."""
    if valor is None:
        return 0.0
    texto = valor.strip().replace(",", ".")
    try:
        return float(texto)
    except ValueError:
        return 0.0


def limpar_nome(nome):
    """Remove espacos extras e padroniza a capitalizacao do nome."""
    return " ".join(nome.split()).title()


def limpar_ra(ra):
    """Mantem apenas os digitos do RA (ex.: 'RA100004' -> '100004')."""
    digitos = "".join(c for c in ra if c.isdigit())
    return digitos if digitos else "SEM RA"


def calcular_media_bimestre(nota, tf):
    """Media ponderada do bimestre: nota peso 8 + TF peso 2."""
    return (nota * PESO_NOTA + tf * PESO_TF) / (PESO_NOTA + PESO_TF)


# ---------------------------------------------------------------------------
# Lancamento no portal (simulado) com Retry
# ---------------------------------------------------------------------------
@retry(
    stop=stop_after_attempt(MAX_TENTATIVAS),
    wait=wait_fixed(0.5),
    retry=retry_if_exception_type(ConnectionError),
    reraise=True,
)
def lancar_nota_portal(aluno):
    """Simula o envio da nota ao portal, com falha aleatoria de rede."""
    logger.info("Tentando lancar nota de %s no portal...", aluno["nome"])
    if random.random() < CHANCE_FALHA_REDE:
        logger.warning("Falha de rede ao lancar nota de %s. Nova tentativa...", aluno["nome"])
        raise ConnectionError("Portal indisponivel (falha de rede simulada)")
    logger.info(
        "Nota lancada: %s | RA %s | Media final %.2f | %s",
        aluno["nome"], aluno["ra"], aluno["media_final"], aluno["situacao"],
    )
    return True


# ---------------------------------------------------------------------------
# Produtor e Consumidor
# ---------------------------------------------------------------------------
def produtor(fila, caminho_csv=CAMINHO_CSV, quantidade=QUANTIDADE_ALUNOS):
    """Le o CSV da AULA07 e coloca os primeiros alunos na fila."""
    logger.info("Produtor: lendo %s", caminho_csv)
    with open(caminho_csv, "r", encoding="utf-8", newline="") as arquivo:
        leitor = csv.DictReader(arquivo, delimiter=";")
        for indice, linha in enumerate(leitor):
            if indice >= quantidade:
                break
            fila.put(linha)
            logger.info("Produtor: aluno '%s' adicionado na fila", linha["Nome"].strip())
    logger.info("Produtor: %d alunos enfileirados", fila.qsize())


def processar_aluno(linha):
    """Limpa os dados de uma linha do CSV e calcula medias e situacao."""
    media_bimestre1 = calcular_media_bimestre(limpar_nota(linha["Nota01"]), limpar_nota(linha["TF01"]))
    media_bimestre2 = calcular_media_bimestre(limpar_nota(linha["Nota02"]), limpar_nota(linha["TF02"]))
    media_final = (media_bimestre1 + media_bimestre2) / 2
    situacao = "APROVADO" if media_final >= MEDIA_APROVACAO else "REPROVADO"
    return {
        "nome": limpar_nome(linha["Nome"]),
        "ra": limpar_ra(linha["RA"]),
        "media_bimestre1": round(media_bimestre1, 2),
        "media_bimestre2": round(media_bimestre2, 2),
        "media_final": round(media_final, 2),
        "situacao": situacao,
    }


def consumidor(fila, resultados):
    """Worker: retira alunos da fila, processa e lanca no portal."""
    while not fila.empty():
        linha = fila.get()
        try:
            aluno = processar_aluno(linha)
            logger.info(
                "Consumidor: %s | B1 %.2f | B2 %.2f | Final %.2f | %s",
                aluno["nome"], aluno["media_bimestre1"], aluno["media_bimestre2"],
                aluno["media_final"], aluno["situacao"],
            )
            lancar_nota_portal(aluno)
            aluno["lancado"] = True
        except ConnectionError:
            logger.error("Consumidor: nota de %s NAO lancada apos %d tentativas", aluno["nome"], MAX_TENTATIVAS)
            aluno["lancado"] = False
        except Exception as erro:  # noqa: BLE001 - registra qualquer erro sem parar a fila
            logger.exception("Consumidor: erro inesperado ao processar %s: %s", linha, erro)
            aluno = None
        finally:
            fila.task_done()
        if aluno:
            resultados.append(aluno)


def main():
    """Monta a fila, roda o produtor e dispara o worker consumidor."""
    logger.info("===== Inicio do Bot de Faturamento Avancado (Lab 13) =====")
    fila_alunos = queue.Queue()
    resultados = []

    produtor(fila_alunos)

    worker = threading.Thread(target=consumidor, args=(fila_alunos, resultados), name="Worker-1")
    worker.start()
    fila_alunos.join()  # espera todos os itens da fila serem processados
    worker.join()

    lancados = sum(1 for aluno in resultados if aluno["lancado"])
    aprovados = sum(1 for aluno in resultados if aluno["situacao"] == "APROVADO")
    logger.info(
        "Resumo: %d processados | %d lancados | %d falharam | %d aprovados | %d reprovados",
        len(resultados), lancados, len(resultados) - lancados, aprovados, len(resultados) - aprovados,
    )
    logger.info("===== Fim do Bot de Faturamento Avancado =====")
    return resultados


if __name__ == "__main__":
    main()
