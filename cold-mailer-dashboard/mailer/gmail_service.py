from __future__ import annotations

import imaplib
import re
import smtplib
import ssl
from datetime import datetime
from email import message_from_bytes
from email.header import decode_header
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr, parsedate_to_datetime

from .config import Account


SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465
IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993


def send_email(account: Account, message: dict[str, object]) -> str:
    if not account.configured:
        raise RuntimeError(f"{account.label}: uzupełnij adres Gmail i hasło aplikacji.")
    recipient = str(message["recipient"]).strip()
    domain = account.email.partition("@")[2] or None
    mail_message_id = make_msgid(domain=domain)
    email_message = EmailMessage()
    email_message["From"] = account.email
    email_message["To"] = recipient
    email_message["Subject"] = str(message["subject"])
    email_message["Message-ID"] = mail_message_id
    email_message["X-Mailer"] = "Lokalny Mailer/1.1"
    email_message.set_content(str(message["body"]))

    context = ssl.create_default_context()
    with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=context, timeout=30) as smtp:
        smtp.login(account.email, account.app_password)
        smtp.send_message(email_message)
    return mail_message_id


def _decoded_header(value: str | None) -> str:
    if not value:
        return ""
    parts: list[str] = []
    for chunk, encoding in decode_header(value):
        if isinstance(chunk, bytes):
            parts.append(chunk.decode(encoding or "utf-8", errors="replace"))
        else:
            parts.append(chunk)
    return "".join(parts)


def normalize_subject(value: str) -> str:
    subject = _decoded_header(value).strip().lower()
    prefix = re.compile(r"^\s*(re|fw|fwd|odp|sv|aw)\s*:\s*", re.IGNORECASE)
    while prefix.match(subject):
        subject = prefix.sub("", subject, count=1)
    return " ".join(subject.split())


def _reply_time(date_header: str | None) -> str:
    try:
        parsed = parsedate_to_datetime(date_header or "")
        if parsed.tzinfo is None:
            parsed = parsed.astimezone()
        return parsed.isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError):
        return datetime.now().astimezone().isoformat(timespec="seconds")


def _is_not_older(candidate_date: str, sent_at: object) -> bool:
    try:
        candidate = datetime.fromisoformat(candidate_date)
        sent = datetime.fromisoformat(str(sent_at))
        return candidate >= sent
    except (TypeError, ValueError):
        return False


_IMAP_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def imap_date(value: datetime) -> str:
    """Data w formacie IMAP (np. 01-Dec-2026) niezależnie od języka systemu.

    strftime("%b") zależy od ustawień regionalnych i na polskim systemie mógłby
    zwrócić "gru", którego serwer IMAP nie rozumie.
    """
    return f"{value.day:02d}-{_IMAP_MONTHS[value.month - 1]}-{value.year}"


def find_replies(account: Account, sent_messages: list[dict[str, object]]) -> list[tuple[int, str]]:
    """Szuka w INBOX odpowiedzi na wysłane wiadomości.

    Dopasowanie:
      1. dokładne - nagłówki In-Reply-To / References zawierają Message-ID naszej wiadomości
         (działa dla wysyłki SMTP, gdzie znamy Message-ID);
      2. ostrożne - nadawca odpowiedzi == adresat naszej wiadomości, temat po usunięciu
         przedrostków Re:/Odp:/Fwd: jest taki sam, a data odpowiedzi nie jest wcześniejsza
         niż data wysyłki (działa także dla wysyłki ręcznej w Gmailu).
    Skrzynka jest otwierana tylko do odczytu, a treść maili nie jest pobierana (BODY.PEEK nagłówków),
    więc sprawdzanie nie oznacza wiadomości jako przeczytanych.
    """
    if not sent_messages:
        return []
    if not account.configured:
        raise RuntimeError(f"{account.label}: konto nie jest skonfigurowane.")

    sent_dates = [str(item.get("sent_at") or "") for item in sent_messages if item.get("sent_at")]
    try:
        since = imap_date(datetime.fromisoformat(min(sent_dates)))
    except ValueError:
        since = imap_date(datetime.now())

    context = ssl.create_default_context()
    with imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, ssl_context=context, timeout=30) as mailbox:
        mailbox.login(account.email, account.app_password)
        status, _ = mailbox.select("INBOX", readonly=True)
        if status != "OK":
            raise RuntimeError("Nie udało się otworzyć skrzynki odbiorczej.")
        status, data = mailbox.search(None, "SINCE", since)
        if status != "OK" or not data:
            return []
        identifiers = data[0].split()[-500:]
        candidates: list[dict[str, str]] = []
        query = "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID IN-REPLY-TO REFERENCES)])"
        for identifier in identifiers:
            status, payload = mailbox.fetch(identifier, query)
            if status != "OK" or not payload:
                continue
            raw = next((part[1] for part in payload if isinstance(part, tuple)), b"")
            if not raw:
                continue
            parsed = message_from_bytes(raw)
            sender = parseaddr(_decoded_header(parsed.get("From")))[1].lower()
            if not sender or sender == account.email.lower():
                continue
            candidates.append(
                {
                    "sender": sender,
                    "subject": normalize_subject(parsed.get("Subject", "")),
                    "references": " ".join(
                        filter(None, (parsed.get("In-Reply-To", ""), parsed.get("References", "")))
                    ),
                    "date": _reply_time(parsed.get("Date")),
                }
            )

    matches: list[tuple[int, str]] = []
    for sent in sent_messages:
        expected_id = str(sent.get("message_id") or "").strip()
        expected_sender = str(sent.get("recipient") or "").strip().lower()
        expected_subject = normalize_subject(str(sent.get("subject") or ""))
        for candidate in candidates:
            exact_thread = bool(expected_id and expected_id in candidate["references"])
            careful_fallback = (
                candidate["sender"] == expected_sender
                and candidate["subject"] == expected_subject
                and _is_not_older(candidate["date"], sent.get("sent_at"))
            )
            if exact_thread or careful_fallback:
                matches.append((int(sent["id"]), candidate["date"]))
                break
    return matches
