"""Processamento resiliente da fila de notas da Aula 07."""

from __future__ import annotations

import asyncio
import csv
import logging
import random
from logging.handlers import RotatingFileHandler
from pathlib import Path
from queue import Queue
from threading import Lock
from typing import Any

from tenacity import retry, stop_after_attempt


PASTA_AULA13 = Path(__file__).resolve().parent
PASTA_REPOSITORIO = PASTA_AULA13.parent
ARQUIVO_CSV = PASTA_REPOSITORIO / "AULA07" / "notas_alunos.csv"
ARQUIVO_LOG = PASTA_AULA13 / "app_rpa.log"
SENTINELA = object()


def configurar_logging() -> logging.Logger:
    logger = logging.getLogger("bot_faturamento_avancado")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if not logger.handlers:
        handler = RotatingFileHandler(
            ARQUIVO_LOG,
            maxBytes=1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s - %(message)s"
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)

    return logger


logger = configurar_logging()
print_lock = Lock()


def limpar_numero(valor: Any) -> float:
    """Converte notas sujas em float; valores invalidos tornam-se zero."""
    if valor is None:
        return 0.0

    texto = str(valor).strip().replace(" ", "")
    if not texto or texto.upper() in {"FALTOU", "N/A", "NA", "-"}:
        return 0.0

    texto = texto.replace(",", ".")
    try:
        return float(texto)
    except (TypeError, ValueError):
        return 0.0


def limpar_nome(nome: Any) -> str:
    if nome is None:
        return ""
    return " ".join(str(nome).split()).title()


limpar_valor = limpar_numero


def calcular_media_bimestre(nota: Any, tf: Any) -> float:
    return limpar_numero(nota) * 0.8 + limpar_numero(tf) * 0.2


def calcular_medias(aluno: dict[str, Any]) -> tuple[float, float, float, str]:
    media1 = calcular_media_bimestre(
        aluno.get("Nota01"), aluno.get("TF01")
    )
    media2 = calcular_media_bimestre(
        aluno.get("Nota02", aluno.get("Notao2")), aluno.get("TF02")
    )
    media_final = (media1 + media2) / 2
    resultado = "APROVADO" if media_final >= 6 else "REPROVADO"
    return media1, media2, media_final, resultado


def produtor(fila: Queue, caminho_csv: Path | str = ARQUIVO_CSV, limite: int = 10) -> None:
    """Le o CSV e coloca os primeiros registros na fila."""
    try:
        with Path(caminho_csv).open(mode="r", encoding="utf-8", newline="") as arquivo:
            leitor = csv.DictReader(arquivo, delimiter=";")
            for indice, aluno in enumerate(leitor):
                if indice >= limite:
                    break
                fila.put(aluno)
                logger.info("Aluno enfileirado: %s", limpar_nome(aluno.get("Nome")))
    except FileNotFoundError:
        logger.exception("Arquivo CSV nao encontrado: %s", caminho_csv)
        raise
    finally:
        fila.put(SENTINELA)


@retry(stop=stop_after_attempt(3), reraise=True)
def lancar_nota_portal(aluno: dict[str, Any]) -> str:
    """Simula o lancamento no portal e falha aleatoriamente."""
    nome = limpar_nome(aluno.get("Nome"))
    if random.random() < 0.3:
        logger.warning("Falha simulada de rede ao lancar nota de %s", nome)
        raise ConnectionError(f"Instabilidade de rede ao lancar a nota de {nome}")

    logger.info("Nota lancada no portal para %s", nome)
    return "lancado"


lancar_nota = lancar_nota_portal


def consumidor(fila: Queue) -> None:
    """Retira registros da fila, calcula medias e simula o lancamento."""
    while True:
        aluno = fila.get()
        try:
            if aluno is SENTINELA:
                return

            nome = limpar_nome(aluno.get("Nome"))
            media1, media2, media_final, resultado = calcular_medias(aluno)

            try:
                lancar_nota_portal(aluno)
            except ConnectionError:
                logger.error("Lancamento falhou apos todas as tentativas: %s", nome)
            else:
                logger.info(
                    "Resultado processado: %s | Media 1: %.2f | Media 2: %.2f "
                    "| Final: %.2f | %s",
                    nome,
                    media1,
                    media2,
                    media_final,
                    resultado,
                )
                with print_lock:
                    print(
                        f"{nome}: media 1={media1:.2f}, media 2={media2:.2f}, "
                        f"final={media_final:.2f} - {resultado}"
                    )
        finally:
            fila.task_done()


async def lancar_nota_assincrono(aluno: dict[str, Any]) -> str:
    """Executa a simulacao com retry sem bloquear o loop asyncio."""
    return await asyncio.to_thread(lancar_nota_portal, aluno)


def main() -> int:
    fila: Queue = Queue()
    produtor(fila)
    consumidor(fila)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
