"""Azure OpenAI mini smoke test — for the chat/assistant path."""
from __future__ import annotations

import sys
import time

from api.config import settings


def main() -> int:
    print(f"endpoint           = {settings.azure_openai_mini_endpoint or '<EMPTY>'}")
    print(f"deployment         = {settings.azure_openai_mini_deployment or '<EMPTY>'}")
    print(f"api_version        = {settings.azure_openai_mini_api_version}")
    key = settings.azure_openai_mini_api_key or ""
    print(f"api_key (len/tail) = {len(key)} / ...{key[-4:] if key else '<EMPTY>'}")
    print()

    if not (key and settings.azure_openai_mini_endpoint
            and settings.azure_openai_mini_deployment):
        print("FAIL: one or more of api_key/endpoint/deployment is empty.")
        return 2

    from langchain_openai import AzureChatOpenAI
    from langchain_core.messages import HumanMessage, SystemMessage

    client = AzureChatOpenAI(
        azure_endpoint=settings.azure_openai_mini_endpoint,
        azure_deployment=settings.azure_openai_mini_deployment,
        api_version=settings.azure_openai_mini_api_version,
        api_key=settings.azure_openai_mini_api_key,
        temperature=0.0,
        timeout=30,
    )
    print("Calling Azure mini (timeout=30s)...")
    t0 = time.monotonic()
    try:
        resp = client.invoke([
            SystemMessage(content="Reply with the single word: OK"),
            HumanMessage(content="ping"),
        ])
    except Exception as e:  # noqa: BLE001
        elapsed = time.monotonic() - t0
        print(f"FAIL after {elapsed:.1f}s: {type(e).__name__}: {e}")
        return 1
    elapsed = time.monotonic() - t0
    print(f"OK in {elapsed:.1f}s — response: {resp.content!r}")
    usage = getattr(resp, "usage_metadata", None)
    if usage:
        print(f"usage: {usage}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
