
"""
Laboratório 13 - Arquitetura Orientada a Filas, Resiliência e Logs
-------------------------------------------------------------------
- Produtor  : lê o CSV da AULA07 e coloca os 10 primeiros alunos na fila.
- Consumidor: retira da fila, limpa os dados, calcula médias e situação.
- Retry     : lançamento da nota no portal (simulado) com até 3 tentativas (tenacity).
- Logs      : RotatingFileHandler em app_rpa.log (1 MB por arquivo).

Instalação (uma vez):  pip install tenacity
"""

import csv
import logging
import queue
import random
import re
import threading
import time
import unicodedata
from logging.handlers import RotatingFileHandler
from pathlib import Path

from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_fixed,
    before_sleep_log,
)


PASTA_ATUAL = Path(__file__).resolve().parent
ARQUIVO_LOG = PASTA_ATUAL / "app_rpa.log"


CAMINHOS_CSV = [
    PASTA_ATUAL.parent / "AULA07" / "notas_alunos.csv",
    PASTA_ATUAL / "AULA07" / "notas_alunos.csv",
    PASTA_ATUAL / "notas_alunos.csv",
]

QTD_ALUNOS = 10          
QTD_TRABALHADORES = 3    
PROBABILIDADE_FALHA = 0.5  
ESPERA_ENTRE_TENTATIVAS = 1  
FIM_DA_FILA = None       



def configurar_logs() -> logging.Logger:
    logger = logging.getLogger("rpa")
    logger.setLevel(logging.INFO)
    if logger.handlers:          
        return logger

    formato = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(threadName)-12s | %(message)s"
    )

    arquivo = RotatingFileHandler(
        ARQUIVO_LOG, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    arquivo.setFormatter(formato)

    console = logging.StreamHandler()
    console.setFormatter(formato)

    logger.addHandler(arquivo)
    logger.addHandler(console)
    return logger


log = configurar_logs()



def normalizar(texto: str) -> str:
    """minúsculo, sem acento, sem espaços/símbolos: 'Nota 1' -> 'nota1'."""
    texto = unicodedata.normalize("NFKD", str(texto))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", texto.lower())


def limpar_nota(valor) -> float:
    """Converte '8,5 ', ' 7.0', 'FALTOU', 'N/A', '' ... em número. Inválido = 0."""
    if valor is None:
        return 0.0
    texto = str(valor).strip().replace(",", ".")
    try:
        numero = float(texto)
    except ValueError:        
        return 0.0
    if numero != numero:      
        return 0.0
    return numero


def limpar_texto(valor) -> str:
    return " ".join(str(valor or "").split())


def detectar_colunas(cabecalho: list[str]) -> dict:
    """
    Descobre quais colunas são nome, RA, nota e TF de cada bimestre,
    mesmo que os nomes variem (Nota1, nota_1, N1, TF1, TF_B1 ...).
    Se não conseguir pelo nome, usa a ordem: nome, RA, nota1, tf1, nota2, tf2.
    """
    norm = {col: normalizar(col) for col in cabecalho}
    mapa = {"nome": None, "ra": None, "n1": None, "tf1": None, "n2": None, "tf2": None}

    for col, n in norm.items():
        if mapa["nome"] is None and "nome" in n:
            mapa["nome"] = col
        elif mapa["ra"] is None and (n in ("ra", "matricula") or n.startswith("ra")):
            mapa["ra"] = col
        elif "tf" in n or "trabalho" in n:
            if "2" in n and mapa["tf2"] is None:
                mapa["tf2"] = col
            elif "1" in n and mapa["tf1"] is None:
                mapa["tf1"] = col
        elif "nota" in n or n.startswith("n") or "prova" in n or "bim" in n:
            if "2" in n and mapa["n2"] is None:
                mapa["n2"] = col
            elif "1" in n and mapa["n1"] is None:
                mapa["n1"] = col

    if None in mapa.values():     
        log.warning("Colunas não identificadas pelo nome %s; usando ordem padrão.", mapa)
        if len(cabecalho) < 6:
            raise ValueError(
                f"CSV com {len(cabecalho)} colunas; esperado ao menos 6 "
                f"(nome, RA, nota1, TF1, nota2, TF2). Cabeçalho: {cabecalho}"
            )
        mapa = dict(zip(["nome", "ra", "n1", "tf1", "n2", "tf2"], cabecalho[:6]))
    return mapa


def media_bimestre(nota, tf) -> float:
    """Nota (peso 8) + TF (peso 2)."""
    return (limpar_nota(nota) * 8 + limpar_nota(tf) * 2) / 10


def processar_aluno(linha: dict, colunas: dict) -> dict:
    nome = limpar_texto(linha.get(colunas["nome"]))
    ra = limpar_texto(linha.get(colunas["ra"]))
    m1 = media_bimestre(linha.get(colunas["n1"]), linha.get(colunas["tf1"]))
    m2 = media_bimestre(linha.get(colunas["n2"]), linha.get(colunas["tf2"]))
    media_final = (m1 + m2) / 2
    situacao = "APROVADO" if media_final >= 6 else "REPROVADO"
    return {
        "nome": nome,
        "ra": ra,
        "media1": round(m1, 2),
        "media2": round(m2, 2),
        "media_final": round(media_final, 2),
        "situacao": situacao,
    }



@retry(
    stop=stop_after_attempt(3),
    wait=wait_fixed(ESPERA_ENTRE_TENTATIVAS),
    retry=retry_if_exception_type(ConnectionError),
    before_sleep=before_sleep_log(log, logging.WARNING),
    reraise=True,
)
def lancar_nota_portal(resultado: dict) -> bool:
    """Simula o envio da nota ao portal. Pode falhar por instabilidade de rede."""
    time.sleep(0.2)  
    if random.random() < PROBABILIDADE_FALHA:
        raise ConnectionError(
            f"Falha de rede ao lançar a nota de {resultado['nome']}"
        )
    log.info(
        "Nota lançada no portal: %s (RA %s) -> média %.2f - %s",
        resultado["nome"], resultado["ra"],
        resultado["media_final"], resultado["situacao"],
    )
    return True



def abrir_csv() -> Path:
    for caminho in CAMINHOS_CSV:
        if caminho.exists():
            return caminho
    raise FileNotFoundError(
        "notas_alunos.csv não encontrado. Procurei em:\n  "
        + "\n  ".join(str(c) for c in CAMINHOS_CSV)
    )


def produtor(fila: queue.Queue, colunas_saida: dict) -> None:
    """Lê o CSV e coloca os primeiros alunos na fila."""
    try:
        caminho = abrir_csv()
        log.info("Produtor lendo: %s", caminho)

        linhas = None
        for codificacao in ("utf-8-sig", "latin-1"):
            try:
                with open(caminho, newline="", encoding=codificacao) as f:
                    leitor = csv.DictReader(f, delimiter=";")
                    cabecalho = [c.strip() for c in (leitor.fieldnames or [])]
                    leitor.fieldnames = cabecalho
                    linhas = list(leitor)
                break
            except UnicodeDecodeError:
                continue
        if linhas is None:
            raise ValueError("Não foi possível ler o CSV (codificação desconhecida).")

        colunas_saida.update(detectar_colunas(cabecalho))
        log.info("Colunas detectadas: %s", colunas_saida)

        total = 0
        for indice, linha in enumerate(linhas[:QTD_ALUNOS], start=1):
            fila.put((indice, linha))
            total += 1
            log.info("Produtor enfileirou o aluno #%d", indice)
        log.info("Produtor terminou: %d alunos na fila.", total)
    except Exception:
        log.exception("Erro no produtor")
    finally:
        for _ in range(QTD_TRABALHADORES):   
            fila.put(FIM_DA_FILA)


def consumidor(fila: queue.Queue, colunas: dict, resultados: list, trava: threading.Lock) -> None:
    """Trabalhador: retira da fila, calcula, lança no portal (com retry)."""
    while True:
        item = fila.get()
        try:
            if item is FIM_DA_FILA:
                return
            indice, linha = item
            try:
                resultado = processar_aluno(linha, colunas)
                log.info(
                    "Processado #%d %s: M1=%.2f M2=%.2f Final=%.2f %s",
                    indice, resultado["nome"], resultado["media1"],
                    resultado["media2"], resultado["media_final"],
                    resultado["situacao"],
                )
                try:
                    lancar_nota_portal(resultado)
                    resultado["lancamento"] = "OK"
                except ConnectionError as erro:
                    log.error("Desistindo após 3 tentativas: %s", erro)
                    resultado["lancamento"] = "FALHOU"
                with trava:
                    resultados.append((indice, resultado))
            except Exception:
                log.exception("Erro ao processar o aluno #%d", indice)
        finally:
            fila.task_done()


def main() -> None:
    log.info("=== Início do robô ===")
    fila: queue.Queue = queue.Queue()
    colunas: dict = {}
    resultados: list = []
    trava = threading.Lock()

    
    t_prod = threading.Thread(target=produtor, args=(fila, colunas), name="Produtor")
    t_prod.start()
    t_prod.join()

    trabalhadores = [
        threading.Thread(
            target=consumidor, args=(fila, colunas, resultados, trava),
            name=f"Consumidor-{i}",
        )
        for i in range(1, QTD_TRABALHADORES + 1)
    ]
    for t in trabalhadores:
        t.start()

    fila.join()
    for t in trabalhadores:
        t.join()

    
    resultados.sort(key=lambda par: par[0])
    print("\n" + "=" * 78)
    print(f"{'#':<3}{'Nome':<28}{'M1':>6}{'M2':>6}{'Final':>7}  {'Situação':<10}{'Portal'}")
    print("-" * 78)
    for indice, r in resultados:
        print(f"{indice:<3}{r['nome'][:27]:<28}{r['media1']:>6.2f}{r['media2']:>6.2f}"
              f"{r['media_final']:>7.2f}  {r['situacao']:<10}{r['lancamento']}")
    print("=" * 78)
    ok = sum(1 for _, r in resultados if r["lancamento"] == "OK")
    log.info("=== Fim: %d processados, %d lançados, %d falharam ===",
             len(resultados), ok, len(resultados) - ok)


if __name__ == "__main__":
    main() 