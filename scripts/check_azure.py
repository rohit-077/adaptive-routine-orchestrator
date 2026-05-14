"""Azure OpenAI smoke test — verifies planner credentials end-to-end.

Run: python scripts/check_azure.py
"""
from __future__ import annotations

import time
import sys

from api.config import settings


def main() -> int:
    print(f"provider           = {settings.planner_provider}")
    print(f"endpoint           = {settings.azure_openai_endpoint or '<EMPTY>'}")
    print(f"deployment         = {settings.azure_openai_deployment or '<EMPTY>'}")
    print(f"api_version        = {settings.azure_openai_api_version}")
    key = settings.azure_openai_api_key or ""
    print(f"api_key (len/tail) = {len(key)} / ...{key[-4:] if key else '<EMPTY>'}")
    print()

    if not (settings.azure_openai_api_key and settings.azure_openai_endpoint
            and settings.azure_openai_deployment):
        print("FAIL: one or more of api_key/endpoint/deployment is empty.")
        return 2

    try:
        from langchain_openai import AzureChatOpenAI
        from langchain_core.messages import HumanMessage, SystemMessage
    except ImportError as e:
        print(f"FAIL: langchain_openai import error: {e}")
        return 2

    client = AzureChatOpenAI(
        azure_endpoint=settings.azure_openai_endpoint,
        azure_deployment=settings.azure_openai_deployment,
        api_version=settings.azure_openai_api_version,
        api_key=settings.azure_openai_api_key,
        temperature=0.0,
        timeout=30,
    )

    print("Calling Azure (timeout=30s)...")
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
