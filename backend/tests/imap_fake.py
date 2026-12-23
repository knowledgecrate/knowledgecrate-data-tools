"""A small IMAP4rev1 server over TLS for the email automation tests.

It speaks only what services/mail_automation.py uses (CAPABILITY, LOGIN, EXAMINE/SELECT, UID SEARCH,
UID FETCH, LOGOUT) and records every command, so tests can check that nothing ever changes the
mailbox (no STORE, COPY, MOVE, EXPUNGE, or SELECT without read-only).
"""
from __future__ import annotations

import datetime
import re
import socket
import ssl
import tempfile
import threading
from email.message import EmailMessage
from pathlib import Path

HOST = "imap.test.example"


def make_cert(host: str = HOST) -> tuple[str, str]:
    """A self-signed certificate for `host`; returns (cert file, key file)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    d = Path(tempfile.mkdtemp(prefix="kc-imap-"))
    (d / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (d / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                  serialization.NoEncryption()))
    return str(d / "cert.pem"), str(d / "key.pem")


def message(sender="Billing <billing@shop.example>", subject="Your invoice", body="Thanks for your order.",
            attachments=(), html: str | None = None) -> bytes:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = sender, "me@example.com", subject
    m["Date"] = "Wed, 23 Dec 2026 10:15:00 +0530"
    m.set_content(body)
    if html:
        m.add_alternative(html, subtype="html")
    for name, data, mime in attachments:
        main, sub = mime.split("/")
        m.add_attachment(data, maintype=main, subtype=sub, filename=name)
    return m.as_bytes()


_ARG = re.compile(r'"((?:[^"\\]|\\.)*)"|(\S+)')


class FakeIMAP:
    def __init__(self, user="me@example.com", password="app pass word", folders=("INBOX",)):
        self.user, self.password = user, password
        self.folders = set(folders)
        self.messages: dict[int, bytes] = {}
        self.uidvalidity = 7
        self.commands: list[str] = []
        self.logins = 0
        self.cert, self.key = make_cert()
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(self.cert, self.key)
        self.ctx = ctx
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        self.alive = True
        threading.Thread(target=self._serve, daemon=True).start()

    def add(self, raw: bytes) -> int:
        uid = max(self.messages, default=100) + 1
        self.messages[uid] = raw
        return uid

    def client_context(self) -> ssl.SSLContext:
        return ssl.create_default_context(cafile=self.cert)

    def close(self) -> None:
        self.alive = False
        self.sock.close()

    # ------------------------------------------------------------ protocol
    def _serve(self) -> None:
        while self.alive:
            try:
                raw, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._client, args=(raw,), daemon=True).start()

    def _client(self, raw: socket.socket) -> None:
        try:
            conn = self.ctx.wrap_socket(raw, server_side=True)
        except (ssl.SSLError, OSError):
            raw.close()
            return
        f = conn.makefile("rb")
        out = lambda b: conn.sendall(b if isinstance(b, bytes) else b.encode())  # noqa: E731
        out("* OK [CAPABILITY IMAP4rev1 AUTH=PLAIN] fake ready\r\n")
        selected = False
        try:
            while line := f.readline():
                text = line.decode(errors="replace").rstrip("\r\n")
                tag, _, rest = text.partition(" ")
                cmd, _, args = rest.partition(" ")
                cmd = cmd.upper()
                self.commands.append(f"{cmd} {args}" if cmd != "LOGIN" else "LOGIN")
                a = [x or y for x, y in _ARG.findall(args)]
                if cmd == "CAPABILITY":
                    out(f"* CAPABILITY IMAP4rev1 AUTH=PLAIN\r\n{tag} OK done\r\n")
                elif cmd == "LOGIN":
                    self.logins += 1
                    if len(a) == 2 and a[0] == self.user and a[1].replace('\\"', '"') == self.password:
                        out(f"{tag} OK logged in\r\n")
                    else:
                        out(f"{tag} NO [AUTHENTICATIONFAILED] Invalid credentials\r\n")
                elif cmd in ("EXAMINE", "SELECT"):
                    if a and a[0] in self.folders:
                        selected = True
                        nxt = max(self.messages, default=100) + 1
                        out(f"* {len(self.messages)} EXISTS\r\n* OK [UIDVALIDITY {self.uidvalidity}] ok\r\n"
                            f"* OK [UIDNEXT {nxt}] ok\r\n{tag} OK [{'READ-ONLY' if cmd == 'EXAMINE' else 'READ-WRITE'}] done\r\n")
                    else:
                        out(f"{tag} NO no such folder\r\n")
                elif cmd == "UID" and selected:
                    sub, _, spec = args.partition(" ")
                    sub = sub.upper()
                    if sub == "SEARCH":
                        uids = sorted(self.messages)
                        m = re.match(r"UID (\d+):\*", spec, re.I)
                        if m:
                            lo = int(m.group(1))
                            uids = [u for u in uids if u >= lo] or uids[-1:]  # like real servers: * is the highest
                        out(f"* SEARCH {' '.join(map(str, uids))}\r\n{tag} OK done\r\n")
                    elif sub == "FETCH":
                        uid_s, _, what = spec.partition(" ")
                        uid = int(uid_s)
                        msg = self.messages.get(uid)
                        if msg is None:
                            out(f"{tag} OK nothing\r\n")
                            continue
                        seq = sorted(self.messages).index(uid) + 1
                        if "HEADER.FIELDS" in what.upper():
                            head = msg.split(b"\r\n\r\n", 1)[0] if b"\r\n\r\n" in msg else msg.split(b"\n\n", 1)[0]
                            keep = b"\r\n".join(h for h in re.split(rb"\r?\n(?![ \t])", head)
                                                if h.split(b":", 1)[0].lower() in (b"from", b"subject", b"date")) + b"\r\n\r\n"
                            out(f"* {seq} FETCH (UID {uid} RFC822.SIZE {len(msg)} BODY[HEADER.FIELDS (FROM SUBJECT DATE)] {{{len(keep)}}}\r\n")
                            out(keep)
                            out(f")\r\n{tag} OK done\r\n")
                        else:
                            out(f"* {seq} FETCH (UID {uid} BODY[] {{{len(msg)}}}\r\n")
                            out(msg)
                            out(f")\r\n{tag} OK done\r\n")
                    else:
                        out(f"{tag} BAD not supported\r\n")
                elif cmd == "LOGOUT":
                    out(f"* BYE bye\r\n{tag} OK done\r\n")
                    break
                else:
                    out(f"{tag} BAD not supported\r\n")
        except (OSError, ssl.SSLError):
            pass
        finally:
            conn.close()
