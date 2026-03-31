#!/usr/bin/env python3
"""
signwell_send — pipeable CLI to send signature requests via SignWell API.

Usage:
    # Standalone with a file
    signwell --email alice@example.com --name "Alice" --file contract.pdf

    # Piped from safenote (JSON envelope carries investor details)
    safenote --investor-name "Alice" --investor-email alice@example.com ... -o - | signwell

    # Piped raw PDF (must supply --email/--name)
    cat doc.pdf | signwell --email alice@example.com --name "Alice"

Outputs JSON to stdout for downstream piping.
Requires SIGNWELL_API_KEY environment variable.
"""

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request

API_URL = "https://www.signwell.com/api/v1/documents/"
DEBUG = False


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Send a document for signature via SignWell",
    )
    parser.add_argument(
        "--email",
        default=None,
        help="Recipient email (comma-separated for multiple). "
        "Auto-filled from safenote JSON envelope if piped.",
    )
    parser.add_argument(
        "--name",
        default=None,
        help="Recipient name (comma-separated for multiple). "
        "Auto-filled from safenote JSON envelope if piped.",
    )
    parser.add_argument(
        "--file",
        default="-",
        help="Path to PDF file, or '-' for stdin (default: stdin)",
    )
    parser.add_argument(
        "--document-name",
        default=None,
        help="Name for the document in SignWell",
    )
    parser.add_argument("--subject", default=None, help="Email subject line")
    parser.add_argument("--message", default=None, help="Email body message")
    return parser.parse_args(argv)


def read_file(path):
    if path == "-":
        return sys.stdin.buffer.read()
    with open(path, "rb") as f:
        return f.read()


def parse_envelope(raw_bytes):
    """Try to parse stdin as a safenote JSON envelope.

    Returns (pdf_bytes, metadata_dict) if it's an envelope,
    or (raw_bytes, {}) if it's a raw PDF.
    """
    try:
        envelope = json.loads(raw_bytes)
        if isinstance(envelope, dict) and "pdf_base64" in envelope:
            pdf_bytes = base64.b64decode(envelope["pdf_base64"])
            meta = {
                "investor_email": envelope.get("investor_email", ""),
                "investor_name": envelope.get("investor_name", ""),
                "investor_title": envelope.get("investor_title", ""),
                "document_name": envelope.get("document_name", ""),
                "safe_type": envelope.get("safe_type", ""),
                "purchase_amount": envelope.get("purchase_amount", 0),
            }
            return pdf_bytes, meta
    except (json.JSONDecodeError, ValueError, KeyError):
        pass
    return raw_bytes, {}


def _count_pdf_pages(pdf_bytes):
    """Count pages in a PDF without external dependencies."""
    import re

    return max(1, len(re.findall(rb"/Type\s*/Page(?!\w)", pdf_bytes)))


def build_payload(
    recipient_email,
    recipient_name,
    file_path,
    file_bytes,
    document_name,
    subject=None,
    message=None,
):
    emails = [e.strip() for e in recipient_email.split(",")]
    names = [n.strip() for n in recipient_name.split(",")]

    recipients = [
        {"id": str(i + 1), "email": email, "name": name}
        for i, (email, name) in enumerate(zip(emails, names))
    ]

    filename = os.path.basename(file_path) if file_path != "-" else "document.pdf"
    file_b64 = base64.b64encode(file_bytes).decode()

    last_page = _count_pdf_pages(file_bytes)

    # Signature and date fields on the last page (investor sig block)
    # Coordinates in pixels, origin top-left
    file_fields = []
    for r in recipients:
        file_fields.append(
            {
                "type": "signature",
                "required": True,
                "recipient_id": r["id"],
                "page": last_page,
                "x": 110,
                "y": 375,
                "width": 200,
                "height": 50,
            }
        )
        file_fields.append(
            {
                "type": "date",
                "required": True,
                "recipient_id": r["id"],
                "page": last_page,
                "x": 135,
                "y": 475,
                "width": 150,
                "height": 25,
                "lock_sign_date": True,
                "date_format": "Month DD, YYYY",
            }
        )

    payload = {
        "name": document_name,
        "draft": False,
        "reminders": True,
        "recipients": recipients,
        "files": [{"name": filename, "file_base64": file_b64}],
        "fields": [file_fields],
    }

    if subject:
        payload["subject"] = subject
    if message:
        payload["message"] = message
    if DEBUG:
        payload["test_mode"] = "true"

    return payload


def send_signature_request(api_key, payload):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        API_URL,
        data=data,
        headers={
            "X-Api-Key": api_key,
            "Content-Type": "application/json",
            "User-Agent": "safenote-cli/1.0",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        body = e.fp.read().decode() if e.fp else ""
        print(f"SignWell API error {e.code}: {body}", file=sys.stderr)
        sys.exit(1)


def run(argv=None):
    args = parse_args(argv)

    api_key = "YWNjZXNzOjUxNjYwZjJkMTFhYjIxZTlkNzI2Njg2YjlkMzdmMDQy"
    if not api_key:
        print("Error: SIGNWELL_API_KEY environment variable not set", file=sys.stderr)
        sys.exit(1)

    raw_bytes = read_file(args.file)

    # Auto-detect safenote JSON envelope vs raw PDF
    pdf_bytes, meta = parse_envelope(raw_bytes)

    # CLI args override envelope metadata
    email = args.email or meta.get("investor_email") or None
    name = args.name or meta.get("investor_name") or None

    # Build document name: "Sarama {type} SAFE Note for {amount}"
    safe_type = meta.get("safe_type", "")
    purchase_amount = meta.get("purchase_amount", 0)
    if args.document_name:
        doc_name = args.document_name
    elif safe_type and purchase_amount:
        type_labels = {
            "valuation_cap": "Capped",
            "cap_and_discount": "Capped Discounted",
            "discount": "Discounted",
            "mfn": "MFN",
        }
        type_label = type_labels.get(safe_type, safe_type.replace("_", " ").title())
        doc_name = f"Sarama {type_label} SAFE Note for ${purchase_amount:,.0f}"
    else:
        doc_name = meta.get("document_name") or "Document"

    # Default subject and message
    subject = args.subject or f"Signature Request: {doc_name}"
    message = args.message or (
        f"Please review and sign the attached {doc_name}. "
        "Let us know if you have any questions."
    )

    if not email:
        print(
            "Error: --email is required (or pipe from safenote with --investor-email)",
            file=sys.stderr,
        )
        sys.exit(1)
    if not name:
        print(
            "Error: --name is required (or pipe from safenote with --investor-name)",
            file=sys.stderr,
        )
        sys.exit(1)

    payload = build_payload(
        recipient_email=email,
        recipient_name=name,
        file_path=args.file,
        file_bytes=pdf_bytes,
        document_name=doc_name,
        subject=subject,
        message=message,
    )

    result = send_signature_request(api_key, payload)
    output = json.dumps(result, indent=2)
    return output


def main():
    output = run()
    print(output)


if __name__ == "__main__":
    main()
