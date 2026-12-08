"""
Lab 12 - Integracao de Sistemas via APIs REST e Notificacoes por E-mail
Aluna: Joyce Nascimento de Carvalho - RA 6326057

Fluxo do bot:
    1. Consome a AwesomeAPI (GET) e busca a cotacao atual do Dolar (USD-BRL).
    2. Extrai o valor de compra ('bid') do JSON retornado.
    3. Envia um alerta por e-mail via SMTP (smtplib + email.mime).
    4. Envia o mesmo alerta pela Gmail API (OAuth 2.0 + users.messages.send).

Credenciais SMTP (variaveis de ambiente - nunca no codigo):
    EMAIL_REMETENTE, EMAIL_SENHA_APP, EMAIL_DESTINATARIO

Gmail API: credentials.json (baixado do Google Cloud Console) na pasta AULA12.
O token.json e gerado no primeiro login. Nenhum dos dois vai para o Git.

Se as credenciais nao estiverem configuradas (ou MOCK_EMAIL=true),
o e-mail e apenas impresso no terminal (modo mock).
"""

import base64
import os
import smtplib
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

import requests

URL_COTACAO = "https://economia.awesomeapi.com.br/json/last/USD-BRL"
SMTP_SERVIDOR = "smtp.gmail.com"
SMTP_PORTA = 587
SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

PASTA = Path(__file__).resolve().parent
CREDENCIAIS = Path(os.getenv("GOOGLE_CREDENTIALS_FILE", PASTA / "credentials.json"))
TOKEN = Path(os.getenv("GOOGLE_TOKEN_FILE", PASTA / "token.json"))


# ---------------------------------------------------------------------------
# 1 e 2 - Consumo da API e processamento do JSON
# ---------------------------------------------------------------------------
def buscar_cotacao_dolar():
    """Faz GET na AwesomeAPI e devolve o valor de compra (bid) do Dolar."""
    resposta = requests.get(URL_COTACAO, timeout=10)
    resposta.raise_for_status()           # erro HTTP (404, 500...) vira excecao
    dados = resposta.json()               # JSON -> dicionario Python
    # Formato: {"USDBRL": {"code": "USD", "bid": "5.4321", ...}}
    cotacao = float(dados["USDBRL"]["bid"])
    return cotacao


# ---------------------------------------------------------------------------
# Funcoes auxiliares de e-mail
# ---------------------------------------------------------------------------
def modo_mock():
    """True quando o envio real deve ser pulado (ex.: no CI)."""
    return os.getenv("MOCK_EMAIL", "").lower() == "true"


def montar_mensagem(cotacao, remetente, destinatario):
    """Monta o e-mail com email.mime (mesmo conteudo para SMTP e Gmail API)."""
    agora = datetime.now().strftime("%d/%m/%Y %H:%M")
    corpo = (
        "Ola!\n\n"
        f"Cotacao atual do Dolar (USD-BRL) em {agora}:\n"
        f"    Valor de compra (bid): R$ {cotacao:.4f}\n\n"
        "Fonte: AwesomeAPI\n"
        "-- Bot de Cotacao (Lab 12 - RPA UNIFAAT)"
    )
    msg = MIMEMultipart()
    msg["From"] = remetente
    msg["To"] = destinatario
    msg["Subject"] = f"Alerta de Cotacao: Dolar a R$ {cotacao:.2f}"
    msg.attach(MIMEText(corpo, "plain", "utf-8"))
    return msg


def imprimir_mock(metodo, msg):
    """Mostra o e-mail no terminal em vez de enviar."""
    print(f"[MOCK {metodo}] E-mail NAO enviado (credenciais ausentes ou MOCK_EMAIL=true):")
    print(f"  De     : {msg['From']}")
    print(f"  Para   : {msg['To']}")
    print(f"  Assunto: {msg['Subject']}")
    for parte in msg.get_payload():
        print(parte.get_payload(decode=True).decode("utf-8"))


# ---------------------------------------------------------------------------
# 3 - Envio via SMTP
# ---------------------------------------------------------------------------
def enviar_email_smtp(cotacao):
    """Envia o alerta via smtplib (smtp.gmail.com:587 + STARTTLS)."""
    remetente = os.getenv("EMAIL_REMETENTE")
    senha_app = os.getenv("EMAIL_SENHA_APP")
    destinatario = os.getenv("EMAIL_DESTINATARIO")

    msg = montar_mensagem(
        cotacao,
        remetente or "remetente@exemplo.com",
        destinatario or "destinatario@exemplo.com",
    )

    if modo_mock() or not (remetente and senha_app and destinatario):
        imprimir_mock("SMTP", msg)
        return "mock"

    with smtplib.SMTP(SMTP_SERVIDOR, SMTP_PORTA, timeout=30) as servidor:
        servidor.starttls()                   # criptografa a conexao
        servidor.login(remetente, senha_app)  # Senha de App, nao a senha da conta
        servidor.send_message(msg)
    return "enviado"


# ---------------------------------------------------------------------------
# 4 - Envio via Gmail API
# ---------------------------------------------------------------------------
def obter_servico_gmail():
    """Autentica com OAuth 2.0 (reusa/renova token.json) e devolve o cliente."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    creds = None
    if TOKEN.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            fluxo = InstalledAppFlow.from_client_secrets_file(str(CREDENCIAIS), SCOPES)
            creds = fluxo.run_local_server(port=0)  # abre o navegador para login
        TOKEN.write_text(creds.to_json(), encoding="utf-8")
    return build("gmail", "v1", credentials=creds)


def enviar_email_gmail_api(cotacao):
    """Envia o mesmo alerta pela Gmail API (users.messages.send)."""
    remetente = os.getenv("EMAIL_REMETENTE", "me")
    destinatario = os.getenv("EMAIL_DESTINATARIO")

    msg = montar_mensagem(cotacao, remetente, destinatario or "destinatario@exemplo.com")

    if modo_mock() or not CREDENCIAIS.exists() or not destinatario:
        imprimir_mock("GMAIL API", msg)
        return "mock"

    service = obter_servico_gmail()
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    resposta = service.users().messages().send(userId="me", body={"raw": raw}).execute()
    return f"enviado (id {resposta['id']})"


# ---------------------------------------------------------------------------
# 5 - Execucao
# ---------------------------------------------------------------------------
def main():
    try:
        cotacao = buscar_cotacao_dolar()
    except (requests.RequestException, KeyError, ValueError) as erro:
        print(f"Erro ao consultar a cotacao: {erro}")
        return

    print(f"Cotacao do Dolar (bid): R$ {cotacao:.4f}\n")

    # Cada metodo tem seu proprio try/except: a falha de um nao impede o outro.
    try:
        resultado = enviar_email_smtp(cotacao)
        print(f"SMTP      -> {resultado}\n")
    except Exception as erro:
        print(f"SMTP      -> FALHOU: {erro}\n")

    try:
        resultado = enviar_email_gmail_api(cotacao)
        print(f"Gmail API -> {resultado}")
    except Exception as erro:
        print(f"Gmail API -> FALHOU: {erro}")


if __name__ == "__main__":
    main()
