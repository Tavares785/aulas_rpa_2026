
import os
import requests
import smtplib
import base64

from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

from googleapiclient.discovery import build
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow


URL_API = "https://economia.awesomeapi.com.br/json/last/USD-BRL"

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]



def buscar_cotacao():
    """Consulta a cotação do dólar na AwesomeAPI."""

    try:
        resposta = requests.get(URL_API, timeout=15)

        resposta.raise_for_status()

        dados = resposta.json()

        cotacao = dados["USDBRL"]["bid"]

        print(f"Cotação atual do dólar: R$ {cotacao}")

        return cotacao

    except requests.RequestException as erro:
        print(f"Erro ao consultar a API: {erro}")
        return None

    except (KeyError, ValueError) as erro:
        print(f"Erro ao processar o JSON: {erro}")
        return None



def enviar_email_smtp(cotacao):
    """Envia a cotação utilizando o protocolo SMTP."""

    remetente = os.getenv("EMAIL_REMETENTE")
    senha = os.getenv("EMAIL_SENHA_APP")
    destinatario = os.getenv("EMAIL_DESTINATARIO")

    if not all([remetente, senha, destinatario]):
        raise ValueError(
            "Configure EMAIL_REMETENTE, EMAIL_SENHA_APP "
            "e EMAIL_DESTINATARIO nas variáveis de ambiente."
        )

    assunto = "Alerta: Cotação atual do Dólar"

    corpo = f"""
    Olá!

    Esta é uma notificação automática.

    A cotação atual do dólar (USD/BRL) é:

    R$ {float(cotacao):.4f}

    Consulte a AwesomeAPI para obter atualizações.

    Atenciosamente,
    Bot de Cotação Python
    """

    # Construção da mensagem
    mensagem = MIMEMultipart()

    mensagem["From"] = remetente
    mensagem["To"] = destinatario
    mensagem["Subject"] = assunto

    mensagem.attach(
        MIMEText(corpo, "plain", "utf-8")
    )

    try:
        # Conexão com servidor SMTP do Gmail
        with smtplib.SMTP("smtp.gmail.com", 587) as servidor:

            servidor.ehlo()

            servidor.starttls()

            servidor.ehlo()

            servidor.login(remetente, senha)

            servidor.sendmail(
                remetente,
                destinatario,
                mensagem.as_string()
            )

        print("E-mail enviado com sucesso via SMTP!")

    except smtplib.SMTPException as erro:
        print(f"Erro no envio SMTP: {erro}")
        raise


# ==========================================
# 4. AUTENTICAÇÃO GOOGLE OAUTH 2.0
# ==========================================

def autenticar_gmail():
    """Autentica o usuário para acessar a Gmail API."""

    credenciais = None

    # Verifica se já existe um token salvo
    if os.path.exists("token.json"):

        credenciais = Credentials.from_authorized_user_file(
            "token.json", SCOPES
        )

    # Renova o token quando necessário
    if credenciais and credenciais.expired and credenciais.refresh_token:

        credenciais.refresh(Request())

    # Realiza autenticação inicial
    elif not credenciais or not credenciais.valid:

        fluxo = InstalledAppFlow.from_client_secrets_file(
            "credentials.json", SCOPES
        )

        credenciais = fluxo.run_local_server(port=0)

    # Salva o token para reutilização
    with open("token.json", "w") as arquivo:

        arquivo.write(credenciais.to_json())

    return credenciais


# ==========================================
# 5. ENVIO DE E-MAIL VIA GMAIL API
# ==========================================

def enviar_email_gmail_api(cotacao):
    """Envia a cotação utilizando a Gmail API."""

    remetente = os.getenv("EMAIL_REMETENTE")
    destinatario = os.getenv("EMAIL_DESTINATARIO")

    if not remetente or not destinatario:
        raise ValueError(
            "Configure EMAIL_REMETENTE e EMAIL_DESTINATARIO."
        )

    assunto = "Alerta: Cotação atual do Dólar"

    corpo = f"""
    Olá!

    Esta é uma notificação automática.

    A cotação atual do dólar (USD/BRL) é:

    R$ {float(cotacao):.4f}

    Consulte a AwesomeAPI para obter atualizações.

    Atenciosamente,
    Bot de Cotação Python
    """

    # Monta a mensagem MIME
    mensagem = MIMEText(corpo, "plain", "utf-8")

    mensagem["To"] = destinatario
    mensagem["From"] = remetente
    mensagem["Subject"] = assunto

    # Codifica a mensagem em Base64 URL-safe
    mensagem_codificada = base64.urlsafe_b64encode(
        mensagem.as_bytes()
    ).decode("utf-8")

    try:
        # Autenticação
        credenciais = autenticar_gmail()

        # Criação do serviço Gmail
        service = build(
            "gmail",
            "v1",
            credentials=credenciais
        )

        # Envio da mensagem
        resultado = service.users().messages().send(
            userId="me",
            body={"raw": mensagem_codificada}
        ).execute()

        print("E-mail enviado com sucesso via Gmail API!")
        print("ID da mensagem:", resultado["id"])

    except Exception as erro:
        print(f"Erro no envio pela Gmail API: {erro}")
        raise


# ==========================================
# 6. EXECUÇÃO PRINCIPAL
# ==========================================

def main():

    print("================================")
    print(" BOT DE COTAÇÃO DO DÓLAR")
    print("================================")

    cotacao = buscar_cotacao()

    if cotacao is None:
        print("Não foi possível obter a cotação.")
        return

    print("\nCotação obtida com sucesso!")

    # Envio SMTP
    print("\nIniciando envio via SMTP...")

    enviar_email_smtp(cotacao)

    # Envio Gmail API
    print("\nIniciando envio via Gmail API...")

    enviar_email_gmail_api(cotacao)

    print("\nProcesso finalizado!")


if __name__ == "__main__":
    main()