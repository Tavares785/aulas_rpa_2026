import asyncio
import csv
import logging
from logging.handlers import RotatingFileHandler
import queue
import random
from pathlib import Path

from tenacity import retry, stop_after_attempt, wait_fixed


BASE_DIR = Path(__file__).resolve().parent
CSV_PATH = BASE_DIR.parent / "AULA07" / "notas_alunos.csv"
LOG_PATH = BASE_DIR.parent / "app_rpa.log"


def configurar_logging() -> None:
    """Configura logs rotativos em app_rpa.log."""
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)

    if not logger.handlers:
        handler = RotatingFileHandler(
            LOG_PATH,
            maxBytes=1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s - %(levelname)s - %(message)s"
            )
        )
        logger.addHandler(handler)

        console_handler = logging.StreamHandler()
        console_handler.setFormatter(
            logging.Formatter("%(levelname)s - %(message)s")
        )
        logger.addHandler(console_handler)


def limpar_nota(valor) -> float:
    """Converte uma nota suja em float ou 0 para dados invalidos."""
    if valor is None:
        return 0.0

    texto = str(valor).strip().replace(",", ".")
    try:
        return float(texto)
    except (TypeError, ValueError):
        return 0.0


def calcular_medias(aluno: dict) -> tuple:
    """Calcula as medias dos dois bimestres e o resultado final."""
    nota01 = limpar_nota(aluno.get("Nota01"))
    tf01 = limpar_nota(aluno.get("TF01"))
    nota02 = limpar_nota(aluno.get("Nota02"))
    tf02 = limpar_nota(aluno.get("TF02"))

    media_bimestre01 = (nota01 * 8 + tf01 * 2) / 10
    media_bimestre02 = (nota02 * 8 + tf02 * 2) / 10
    media_final = (media_bimestre01 + media_bimestre02) / 2
    situacao = "APROVADO" if media_final >= 6 else "REPROVADO"

    return media_bimestre01, media_bimestre02, media_final, situacao


@retry(
    stop=stop_after_attempt(3),
    wait=wait_fixed(0.05),
    reraise=True,
)
def lancar_nota_portal(aluno: dict) -> bool:
    """Simula o lancamento no portal, com tres tentativas em falhas aleatorias."""
    nome = aluno["Nome"]
    if random.random() < 0.30:
        logging.warning("Falha simulada ao lancar a nota de %s", nome)
        raise RuntimeError("Instabilidade simulada no portal")

    logging.info(
        "Nota lancada: %s - %s - media %.2f",
        nome,
        aluno["Situacao"],
        aluno["MediaFinal"],
    )
    return True


def produtor(
    fila: "queue.Queue[dict]",
    caminho_csv: Path = CSV_PATH,
    quantidade: int = 10,
) -> None:
    """Le o CSV e coloca os primeiros registros solicitados na fila."""
    with caminho_csv.open("r", encoding="utf-8", newline="") as arquivo:
        leitor = csv.DictReader(arquivo, delimiter=";")
        for indice, registro in enumerate(leitor):
            if indice >= quantidade:
                break

            aluno = {
                "Nome": " ".join(registro["Nome"].split()),
                "RA": " ".join(registro["RA"].split()),
                "Nota01": registro["Nota01"],
                "TF01": registro["TF01"],
                "Nota02": registro["Nota02"],
                "TF02": registro["TF02"],
            }
            fila.put(aluno)
            logging.info("Produtor adicionou %s na fila", aluno["Nome"])


async def lancar_nota_assincrono(aluno: dict) -> bool:
    """Executa o lancamento sem bloquear o loop de processamento."""
    return await asyncio.to_thread(lancar_nota_portal, aluno)


def consumidor(fila: "queue.Queue[dict]") -> None:
    """Remove os alunos da fila, processa e lanca os resultados."""
    while True:
        try:
            aluno = fila.get_nowait()
        except queue.Empty:
            break

        try:
            media01, media02, media_final, situacao = calcular_medias(aluno)
            aluno["MediaBimestre01"] = media01
            aluno["MediaBimestre02"] = media02
            aluno["MediaFinal"] = media_final
            aluno["Situacao"] = situacao

            logging.info(
                "Processado %s: bim1=%.2f, bim2=%.2f, "
                "media=%.2f, %s",
                aluno["Nome"],
                media01,
                media02,
                media_final,
                situacao,
            )

            try:
                asyncio.run(lancar_nota_assincrono(aluno))
            except RuntimeError as erro:
                logging.error(
                    "Lancamento falhou apos 3 tentativas: %s - %s",
                    aluno["Nome"],
                    erro,
                )
        finally:
            fila.task_done()


def main() -> None:
    configurar_logging()
    random.seed(7)

    fila_alunos: "queue.Queue[dict]" = queue.Queue()
    produtor(fila_alunos)
    consumidor(fila_alunos)
    fila_alunos.join()


if __name__ == "__main__":
    main()
