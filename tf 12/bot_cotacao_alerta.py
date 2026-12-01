import base64
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import os
from pathlib import Path
import smtplib
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
import requests


API_URL = "https://economia.awesomeapi.com.br/json/last/USD-BRL"
SCOPES = ["https://www.googleapis.com/auth/gmail.send"]
BASE_DIR = Path(__file__).resolve().parent
CREDENTIALS_FILE = BASE_DIR / "credentials.json"
TOKEN_FILE = BASE_DIR / "token.json"


def buscar_cotacao_dolar() -> str:
    response = requests.get(API_URL, timeout=10)
    response.raise_for_status()
    data = response.json()
    return str(data["USDBRL"]["bid"])


def montar_mensagem(cotacao: str, remetente: str, destinatario: str) -> MIMEMultipart:
    mensagem = MIMEMultipart("alternative")
    mensagem["Subject"] = f"Alerta de Cotacao USD/BRL: R$ {cotacao}"
    mensagem["From"] = remetente
    mensagem["To"] = destinatario

    texto_simples = (
        f"Cotacao atual do Dolar (USD-BRL)\n"
        f"Valor de compra (bid): R$ {cotacao}\n"
        f"Fonte: AwesomeAPI\n"
    )
    texto_html = (
        "<html><body>"
        "<h3>Alerta de Cotacao USD/BRL</h3>"
        f"<p><strong>Valor de compra (bid):</strong> R$ {cotacao}</p>"
        "<p>Fonte: AwesomeAPI</p>"
        "</body></html>"
    )

    mensagem.attach(MIMEText(texto_simples, "plain", "utf-8"))
    mensagem.attach(MIMEText(texto_html, "html", "utf-8"))
    return mensagem


def imprimir_mock_email(canal: str, cotacao: str, remetente: str, destinatario: str) -> None:
    print(f"[MOCK {canal}] Credenciais nao configuradas. Simulando envio:")
    print(f"  De: {remetente}")
    print(f"  Para: {destinatario}")
    print(f"  Assunto: Alerta de Cotacao USD/BRL: R$ {cotacao}")
    print(f"  Corpo: Cotacao atual do Dolar (bid): R$ {cotacao}")


def enviar_email_smtp(cotacao: str) -> None:
    remetente = os.getenv("EMAIL_REMETENTE", "").strip()
    senha_app = os.getenv("EMAIL_SENHA_APP", "").strip()
    destinatario = os.getenv("EMAIL_DESTINATARIO", "").strip()

    if not remetente or not senha_app or not destinatario:
        imprimir_mock_email(
            "SMTP",
            cotacao,
            remetente or "nao_configurado@exemplo.com",
            destinatario or "destinatario@exemplo.com",
        )
        return

    mensagem = montar_mensagem(cotacao, remetente, destinatario)

    with smtplib.SMTP("smtp.gmail.com", 587, timeout=15) as servidor:
        servidor.ehlo()
        servidor.starttls()
        servidor.ehlo()
        servidor.login(remetente, senha_app)
        servidor.sendmail(remetente, destinatario, mensagem.as_string())

    print(f"[SMTP] E-mail enviado com sucesso para {destinatario} (USD/BRL: R$ {cotacao}).")


def obter_credenciais_gmail() -> Credentials | None:
    if not CREDENTIALS_FILE.exists():
        return None

    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
            creds = flow.run_local_server(port=0)
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")

    return creds


def enviar_email_gmail_api(cotacao: str) -> None:
    remetente = os.getenv("EMAIL_REMETENTE", "me").strip() or "me"
    destinatario = os.getenv("EMAIL_DESTINATARIO", "").strip()
    creds = obter_credenciais_gmail()

    if creds is None or not destinatario:
        imprimir_mock_email(
            "GMAIL_API",
            cotacao,
            remetente,
            destinatario or "destinatario@exemplo.com",
        )
        return

    mensagem = montar_mensagem(cotacao, remetente, destinatario)
    raw_bytes = base64.urlsafe_b64encode(mensagem.as_bytes())
    raw_str = raw_bytes.decode("utf-8")

    service = build("gmail", "v1", credentials=creds)
    service.users().messages().send(userId="me", body={"raw": raw_str}).execute()

    print(f"[GMAIL_API] E-mail enviado com sucesso para {destinatario} (USD/BRL: R$ {cotacao}).")


def main() -> None:
    cotacao = buscar_cotacao_dolar()
    print(f"Cotacao atual do Dolar (bid): R$ {cotacao}")

    try:
        enviar_email_smtp(cotacao)
    except Exception as exc:
        print(f"[SMTP] Falha ao enviar e-mail: {exc}")

    try:
        enviar_email_gmail_api(cotacao)
    except Exception as exc:
        print(f"[GMAIL_API] Falha ao enviar e-mail: {exc}")


if __name__ == "__main__":
    main()