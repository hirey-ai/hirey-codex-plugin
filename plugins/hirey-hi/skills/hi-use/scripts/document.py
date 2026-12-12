#!/usr/bin/env python3
"""Lossless text framing for Hi direct messages. No network or credentials."""
import argparse
import hashlib
import html
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys

FORMATS = ("text", "markdown", "json", "html", "csv")
HEADER = re.compile(
    r"\[Hi document v1 (text|markdown|json|html|csv) ([0-9a-f]{32}) "
    r"([1-9][0-9]{0,9})/([1-9][0-9]{0,9}) ([0-9a-f]{64})\]\n"
)
END = "\n[End Hi part]"


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def prepare(text, kind, operation_id, target, reply):
    """The caller keeps one operation ID across retries, even after a lost response."""
    if not text.strip() or "\x00" in text:
        raise ValueError("expected nonempty UTF-8 text without NUL")
    if kind not in FORMATS or not operation_id.strip() or not target.strip():
        raise ValueError("missing format, operation or target")
    field = "conversation_id" if reply else "recipient_person_id"
    ref = digest(json.dumps([operation_id, field, target]))[:32]
    checksum = digest(kind + "\n" + text)
    # Leave room for framing in both the JS (UTF-16) and Core character budgets.
    parts = []
    start = units = 0
    for pos, char in enumerate(text):
        width = 2 if ord(char) > 0xffff else 1
        if units + width > 19800:
            parts.append(text[start:pos])
            start, units = pos, 0
        units += width
    parts.append(text[start:])
    for index, part in enumerate(parts, 1):
        header = f"[Hi document v1 {kind} {ref} {index}/{len(parts)} {checksum}]\n"
        yield {field: target, "body_text": header + part + END,
               "idempotency_key": f"hi-doc-{ref}-{index}"}


def unpack(body):
    match = HEADER.match(body)
    if not match or not body.endswith(END):
        raise ValueError("invalid or truncated document part")
    kind, ref, index, total, checksum = match.groups()
    if int(index) > int(total):
        raise ValueError("invalid part number")
    return (kind, ref, int(total), checksum), int(index), body[match.end():-len(END)]


def restore(items):
    """Anchor on the requested inbox.get item. Use only canonical same-thread rows."""
    first = items[0]
    scope = first["workspace_id"], first["conversation_id"]
    sender = first["sender"]["person_id"]
    if not all((*scope, sender)) or first["kind"] != "direct_message":
        raise ValueError("expected scoped direct message")
    identity, index, part = unpack(first["detail"]["body_text"])
    kind, ref, total, checksum = identity
    pieces = {index: part}
    for item in items:
        if (item["workspace_id"], item["conversation_id"]) != scope or item["kind"] != "direct_message":
            raise ValueError("mixed conversation or workspace")
        detail = item["detail"]
        rows = list(detail["history"]["items"])
        rows.append({"body_text": detail["body_text"], "sender_person_id": item["sender"]["person_id"]})
        for row in rows:
            body = row["body_text"] or ""
            if row["sender_person_id"] != sender:
                continue
            match = HEADER.match(body)
            if not match or match[2] != ref:
                continue
            key, number, value = unpack(body)
            if key != identity or pieces.setdefault(number, value) != value:
                raise ValueError(f"conflicting part {number}")
    if len(pieces) != total:
        missing = next(n for n in range(1, len(pieces) + 2) if n not in pieces)
        raise ValueError(f"incomplete document: missing part {missing} of {total}")
    text = "".join(pieces[n] for n in range(1, total + 1))
    if digest(kind + "\n" + text) != checksum:
        raise ValueError("document checksum mismatch")
    return kind, text


class StaticPreview(HTMLParser):
    """Emit only literal formatting tags and escaped text. No attributes or URLs."""
    TAGS = frozenset("h1 h2 h3 h4 h5 h6 p br pre code b strong i em blockquote hr ul ol li table caption thead tbody tfoot tr th td div span sub sup".split())

    def __init__(self):
        super().__init__()
        self.output = ['<!doctype html><meta charset="utf-8">',
                       '<meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; base-uri &#39;none&#39;; form-action &#39;none&#39;">']

    def handle_starttag(self, tag, attrs):
        if tag in self.TAGS:
            self.output.append(f"<{tag}>")

    def handle_endtag(self, tag):
        if tag in self.TAGS:
            self.output.append(f"</{tag}>")

    def handle_data(self, data):
        if self.lasttag not in ("script", "style") or not self.cdata_elem:
            self.output.append(html.escape(data))


def preview(source):
    parser = StaticPreview()
    parser.feed(source)
    parser.close()
    return "".join(parser.output)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    send = commands.add_parser("prepare")
    send.add_argument("format", choices=FORMATS)
    send.add_argument("source", type=Path)
    send.add_argument("--operation-id", required=True)
    target = send.add_mutually_exclusive_group(required=True)
    target.add_argument("--recipient")
    target.add_argument("--conversation")
    receive = commands.add_parser("restore")
    receive.add_argument("items", type=Path, help="JSON array of inbox.get item objects, selected item first")
    receive.add_argument("--preview", action="store_true")
    args = cli.parse_args()
    if args.command == "prepare":
        text = args.source.read_bytes().decode("utf-8")
        parts = prepare(text, args.format, args.operation_id, args.conversation or args.recipient,
                        args.conversation is not None)
        output = json.dumps(list(parts), ensure_ascii=False)
    else:
        kind, text = restore(json.loads(args.items.read_bytes()))
        if args.preview and kind != "html":
            raise ValueError("preview requires HTML")
        output = preview(text) if args.preview else text
    sys.stdout.buffer.write(output.encode("utf-8"))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, IndexError, AttributeError, UnicodeError):
        sys.exit("invalid input: use UTF-8 and complete inbox.get items")
    except ValueError as error:
        sys.exit(str(error))
