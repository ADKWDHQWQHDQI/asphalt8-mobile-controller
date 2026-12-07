"""Local Root CA and LAN TLS certificate generation for mobile sensor APIs."""

from __future__ import annotations

import datetime
import ipaddress
import socket
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


def detect_lan_ipv4s() -> list[str]:
    """Return active non-loopback IPv4 addresses on this machine."""
    ips: set[str] = set()
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith(("127.", "169.254.")):
                ips.add(ip)
    except OSError:
        pass

    # Fallback probe using UDP connect (no packets sent) to learn primary route IP.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith(("127.", "169.254.")):
                ips.add(ip)
    except OSError:
        pass

    return sorted(ips)


def _generate_rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _ensure_ca(ca_cert_path: Path, ca_key_path: Path) -> tuple[x509.Certificate, rsa.RSAPrivateKey]:
    if ca_cert_path.exists() and ca_key_path.exists():
        cert = x509.load_pem_x509_certificate(ca_cert_path.read_bytes())
        key = serialization.load_pem_private_key(ca_key_path.read_bytes(), password=None)
        if cert.not_valid_after_utc > datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=7):
            return cert, key  # type: ignore[return-value]

    key = _generate_rsa_key()
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Asphalt 8 Mobile Controller"),
        x509.NameAttribute(NameOID.COMMON_NAME, "Asphalt8 Controller Local Root CA"),
    ])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=1825))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_encipherment=False,
                key_cert_sign=True,
                crl_sign=True,
                content_commitment=False,
                data_encipherment=False,
                key_agreement=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    ca_cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    ca_key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return cert, key


def _leaf_matches_ips(server_cert_path: Path, expected_ips: list[str]) -> bool:
    if not server_cert_path.exists():
        return False
    try:
        cert = x509.load_pem_x509_certificate(server_cert_path.read_bytes())
        if cert.not_valid_after_utc <= datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=2):
            return False
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        existing = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
        return all(ip in existing for ip in expected_ips)
    except Exception:
        return False


def ensure_tls_certs(certs_dir: Path, extra_ips: list[str] | None = None) -> dict[str, Path]:
    """Create or refresh local CA and SAN leaf certificates for LAN HTTPS."""
    certs_dir.mkdir(parents=True, exist_ok=True)
    ca_cert_path = certs_dir / "AsphaltControllerCA.crt"
    ca_key_path = certs_dir / "AsphaltControllerCA.key"
    server_cert_path = certs_dir / "server.crt"
    server_key_path = certs_dir / "server.key"

    ca_cert, ca_key = _ensure_ca(ca_cert_path, ca_key_path)

    ips = sorted({"127.0.0.1", *detect_lan_ipv4s(), *(extra_ips or [])})
    if not (_leaf_matches_ips(server_cert_path, ips) and server_key_path.exists()):
        leaf_key = _generate_rsa_key()
        now = datetime.datetime.now(datetime.timezone.utc)
        san_entries: list[x509.GeneralName] = [x509.DNSName("localhost")]
        for ip in ips:
            san_entries.append(x509.IPAddress(ipaddress.ip_address(ip)))

        leaf_subject = x509.Name([
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Asphalt 8 Mobile Controller"),
            x509.NameAttribute(NameOID.COMMON_NAME, ips[-1] if ips else "localhost"),
        ])
        leaf_cert = (
            x509.CertificateBuilder()
            .subject_name(leaf_subject)
            .issuer_name(ca_cert.subject)
            .public_key(leaf_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=5))
            .not_valid_after(now + datetime.timedelta(days=365))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=True,
                    key_encipherment=True,
                    key_cert_sign=False,
                    crl_sign=False,
                    content_commitment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(
                x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),
                critical=False,
            )
            .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
                critical=False,
            )
            .sign(ca_key, hashes.SHA256())
        )
        server_cert_path.write_bytes(leaf_cert.public_bytes(serialization.Encoding.PEM))
        server_key_path.write_bytes(
            leaf_key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
        )

    return {
        "ca_cert": ca_cert_path,
        "server_cert": server_cert_path,
        "server_key": server_key_path,
    }
