"""Poll an Azure Storage queue: print each message with its metadata, then delete it.
Run with --publish to send each stdin line as a message instead.

Auth: DefaultAzureCredential (az login) unless AZURE_STORAGE_CONNECTION_STRING is set.
"""

import argparse
import base64
import binascii
import os
import sys
import time

from azure.identity import DefaultAzureCredential
from azure.storage.queue import QueueClient

ACCOUNT = "AZURE_STORAGE_ACCOUNT"
QUEUE_NAME = os.environ.get("AZURE_QUEUE_NAME", "demo-queue")

MAX_MESSAGE_BYTES = 64 * 1024

DIM = "2"
BODY = "36"


def decode_content(content):
    """Decode a base64 body to text; return it as-is when it is not base64.

    Queue messages written by `az storage message put` or the SDK's default
    encode policy arrive base64-encoded, so printing raw content shows noise.
    """
    if isinstance(content, (bytes, bytearray)):
        content = bytes(content).decode("utf-8", "replace")
    try:
        return base64.b64decode(content, validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        return content


def paint(text, style, color=True):
    return f"\033[{style}m{text}\033[0m" if color else text


def color_enabled(stream):
    if os.environ.get("NO_COLOR"):
        return False
    force = os.environ.get("FORCE_COLOR")
    if force is not None:
        return force.strip().lower() not in ("0", "false")
    return bool(getattr(stream, "isatty", lambda: False)())


def format_message(message, color=True):
    body = decode_content(message.content)
    meta = (
        f"id={message.id} dequeue_count={message.dequeue_count} "
        f"inserted_on={message.inserted_on} expires_on={message.expires_on}"
    )
    return f"{paint(meta, DIM, color)}\n{paint(body, BODY, color)}"


def publish_lines(queue, lines):
    """Send each non-blank line as its own message. Returns how many were sent."""
    sent = 0
    for line in lines:
        body = line.rstrip("\r\n")
        if not body.strip():
            continue
        if len(body.encode("utf-8")) > MAX_MESSAGE_BYTES:
            print(f"skipping a {len(body.encode('utf-8'))}-byte line, queue limit is {MAX_MESSAGE_BYTES}")
            continue
        queue.send_message(body)
        sent += 1
    return sent


def drain_once(queue, handle_message):
    """Handle and delete every visible message. Returns how many were handled."""
    handled = 0
    for message in queue.receive_messages(max_messages=32, visibility_timeout=60):
        try:
            handle_message(message)
        except Exception:
            print(f"handler failed for {message.id}, leaving it queued")
            continue
        queue.delete_message(message)
        handled += 1
    return handled


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--publish",
        action="store_true",
        help="send each stdin line as a message instead of subscribing",
    )
    args = parser.parse_args()

    if connection_string := os.environ.get("AZURE_STORAGE_CONNECTION_STRING"):
        queue = QueueClient.from_connection_string(connection_string, QUEUE_NAME)
    elif account := os.environ.get(ACCOUNT):
        url = f"https://{account}.queue.core.windows.net"
        queue = QueueClient(url, QUEUE_NAME, credential=DefaultAzureCredential())
    else:
        sys.exit(f"set {ACCOUNT} (storage account name) or AZURE_STORAGE_CONNECTION_STRING")

    if args.publish:
        sent = publish_lines(queue, sys.stdin)
        print(f"published {sent} message(s) to {queue.url}")
        return

    color = color_enabled(sys.stdout)
    print(paint(f"subscribed to {queue.url}", DIM, color))
    try:
        while True:
            if not drain_once(
                queue, lambda message: print(format_message(message, color=color))
            ):
                time.sleep(5)
    except KeyboardInterrupt:
        print("stopped")


if __name__ == "__main__":
    main()
