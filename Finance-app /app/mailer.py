"""Надсилання листа з PDF-звітом через SMTP (стандартна бібліотека)."""
import smtplib
import ssl
from email.message import EmailMessage


class MailError(Exception):
    """Помилка налаштування або відправки пошти (текст показується користувачу)."""


def send_report(config, to, subject, body, pdf, filename):
    host = config.get("SMTP_HOST")
    if not host:
        raise MailError("Надсилання пошти не налаштовано: вкажіть SMTP_HOST у змінних середовища.")
    msg = EmailMessage()
    msg["From"] = config.get("SMTP_FROM") or config.get("SMTP_USER") or "noreply@localhost"
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    msg.add_attachment(pdf, maintype="application", subtype="pdf", filename=filename)
    port = int(config.get("SMTP_PORT", 587))
    context = ssl.create_default_context()
    try:
        if port == 465:
            server = smtplib.SMTP_SSL(host, port, timeout=15, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=15)
            if config.get("SMTP_STARTTLS", True):
                server.starttls(context=context)
        with server:
            if config.get("SMTP_USER"):
                server.login(config["SMTP_USER"], config.get("SMTP_PASSWORD", ""))
            server.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        raise MailError("Не вдалося надіслати лист. Перевірте налаштування SMTP і мережу.") from exc
