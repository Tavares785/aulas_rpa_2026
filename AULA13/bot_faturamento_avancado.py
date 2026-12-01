
import csv
import queue
import logging
import random
import asyncio

from pathlib import Path
from logging.handlers import RotatingFileHandler

from tenacity import retry, stop_after_attempt, wait_fixed


# ==================================================
# CONFIGURACAO DE CAMINHOS
# ==================================================

PASTA_ATUAL = Path(__file__).resolve().parent

ARQUIVO_CSV = (
    PASTA_ATUAL.parent
    / "AULA07"
    / "notas_alunos.csv"
)

ARQUIVO_LOG = PASTA_ATUAL / "app_rpa.log"


# ==================================================
# CONFIGURACAO DE LOG ROTATIVO
# ==================================================

logger = logging.getLogger("BotRPA")
logger.setLevel(logging.INFO)

if not logger.handlers:

    handler = RotatingFileHandler(
        ARQUIVO_LOG,
        maxBytes=1_000_000,
        backupCount=5,
        encoding="utf-8"
    )

    formato = logging.Formatter(
        "%(asctime)s - %(levelname)s - %(message)s"
    )

    handler.setFormatter(formato)
    logger.addHandler(handler)


# ==================================================
# FILA DE ALUNOS
# ==================================================

fila_alunos = queue.Queue()


# ==================================================
# LIMPEZA DOS DADOS
# ==================================================

def limpar_nota(valor):

    if valor is None:
        return 0.0

    valor = str(valor).strip().replace(",", ".")

    if valor.upper() in ("", "FALTOU", "N/A", "-"):
        return 0.0

    try:

        nota = float(valor)

        if nota < 0:
            return 0.0

        # Nota máxima: 8 pontos
        return min(nota, 8.0)

    except ValueError:

        return 0.0


def limpar_tf(valor):

    if valor is None:
        return 0.0

    valor = str(valor).strip().replace(",", ".")

    if valor.upper() in ("", "FALTOU", "N/A", "-"):
        return 0.0

    try:

        nota = float(valor)

        if nota < 0:
            return 0.0

        # TF máximo: 2 pontos
        return min(nota, 2.0)

    except ValueError:

        return 0.0


def limpar_texto(valor):

    if valor is None:
        return "0"

    texto = str(valor).strip()

    if texto == "":
        return "0"

    return texto.upper()


# ==================================================
# PRODUTOR
# LEITURA DO CSV E ENVIO PARA A FILA
# ==================================================

def produtor():

    logger.info("Produtor iniciado.")

    try:

        with open(
            ARQUIVO_CSV,
            "r",
            encoding="utf-8-sig",
            newline=""
        ) as arquivo:

            leitor = csv.DictReader(
                arquivo,
                delimiter=";"
            )

            for indice, aluno in enumerate(leitor):

                if indice >= 10:
                    break

                fila_alunos.put(aluno)

                logger.info(
                    "Aluno adicionado na fila: %s",
                    limpar_texto(aluno.get("Nome"))
                )

        logger.info("Produtor finalizado.")

    except FileNotFoundError:

        logger.error(
            "Arquivo CSV não encontrado: %s",
            ARQUIVO_CSV
        )

        raise


# ==================================================
# CALCULO DAS MEDIAS
# ==================================================

def calcular_media_bimestre(nota_limpa, tf_limpo):

    # Nota máxima 8 + TF máximo 2
    media = nota_limpa + tf_limpo

    return round(media, 2)


# ==================================================
# SIMULACAO DE LANCAMENTO NO PORTAL
# RETRY COM TENACITY
# ==================================================

@retry(
    stop=stop_after_attempt(3),
    wait=wait_fixed(1),
    reraise=True
)
def lancar_nota_portal(aluno):

    logger.info(
        "Tentando lançar nota para: %s",
        aluno["nome"]
    )

    if random.random() < 0.4:

        raise ConnectionError(
            "Falha simulada de conexão."
        )

    logger.info(
        "Nota lançada com sucesso para: %s",
        aluno["nome"]
    )

    return True


# ==================================================
# CONSUMIDOR
# LIMPEZA, CALCULO E PROCESSAMENTO
# ==================================================

def consumidor():

    logger.info("Consumidor iniciado.")

    while True:

        try:

            aluno = fila_alunos.get_nowait()

        except queue.Empty:

            break

        try:

            # --------------------------------------
            # LIMPEZA DO NOME E RA
            # --------------------------------------

            nome = limpar_texto(
                aluno.get("Nome")
            )

            ra = (
                str(aluno.get("RA") or "0").strip()
                or "0"
            )

            # --------------------------------------
            # LIMPEZA DAS NOTAS E DOS TFS
            # --------------------------------------

            nota01 = limpar_nota(
                aluno.get("Nota01")
            )

            tf01 = limpar_tf(
                aluno.get("TF01")
            )

            nota02 = limpar_nota(
                aluno.get("Nota02")
            )

            tf02 = limpar_tf(
                aluno.get("TF02")
            )

            # --------------------------------------
            # CALCULO DAS MEDIAS
            # --------------------------------------

            media_1 = calcular_media_bimestre(
                nota01,
                tf01
            )

            media_2 = calcular_media_bimestre(
                nota02,
                tf02
            )

            media_final = round(
                (media_1 + media_2) / 2,
                2
            )

            # --------------------------------------
            # STATUS DO ALUNO
            # --------------------------------------

            status = (
                "APROVADO"
                if media_final >= 6
                else "REPROVADO"
            )

            # --------------------------------------
            # DADOS PROCESSADOS
            # --------------------------------------

            aluno_processado = {

                "nome": nome,
                "ra": ra,

                "media_1": media_1,
                "media_2": media_2,

                "media_final": media_final,

                "status": status
            }

            # --------------------------------------
            # EXIBICAO DOS RESULTADOS
            # --------------------------------------

            print("\n" + "=" * 45)

            print(f"ALUNO: {nome}")
            print(f"RA: {ra}")

            print(f"NOTA 1: {nota01}")
            print(f"TF 1: {tf01}")

            print(f"NOTA 2: {nota02}")
            print(f"TF 2: {tf02}")

            print(f"MEDIA 1: {media_1}")
            print(f"MEDIA 2: {media_2}")

            print(f"MEDIA FINAL: {media_final}")

            print(f"RESULTADO: {status}")

            print("=" * 45)

            logger.info(
                "Aluno processado: %s | RA: %s | "
                "Média final: %.2f | Status: %s",
                nome,
                ra,
                media_final,
                status
            )

            # --------------------------------------
            # TENTATIVA DE LANCAMENTO NO PORTAL
            # --------------------------------------

            try:

                lancar_nota_portal(aluno_processado)

            except ConnectionError as erro:

                logger.error(
                    "Falha após 3 tentativas para %s: %s",
                    nome,
                    erro
                )

        except Exception:

            logger.exception(
                "Erro ao processar aluno."
            )

        finally:

            fila_alunos.task_done()

    logger.info("Consumidor finalizado.")


# ==================================================
# TAREFAS ASSINCRONAS
# ==================================================

async def tarefa_assincrona(nome):

    print(f"Iniciando tarefa: {nome}")

    await asyncio.sleep(2)

    print(f"Tarefa concluída: {nome}")


async def executar_tarefas():

    await asyncio.gather(

        tarefa_assincrona("Leitura de dados"),

        tarefa_assincrona("Verificação de conexão"),

        tarefa_assincrona("Preparação do processamento")

    )


# ==================================================
# FUNCAO PRINCIPAL
# ==================================================

def main():

    print("=" * 50)

    print("       BOT DE FATURAMENTO AVANCADO")

    print("=" * 50)

    logger.info("Iniciando o pipeline RPA.")

    # Executa as tarefas assincronas
    asyncio.run(executar_tarefas())

    # Executa o produtor
    produtor()

    # Executa o consumidor
    consumidor()

    # Aguarda o processamento da fila
    fila_alunos.join()

    logger.info("Pipeline finalizado.")

    print("\nProcessamento finalizado!")

    print(f"Arquivo de log: {ARQUIVO_LOG}")


if __name__ == "__main__":

    main()
