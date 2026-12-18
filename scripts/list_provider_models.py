"""List eligible models for a configured LUNA provider."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import get_args

sys.path.insert(0, str(Path(__file__).parents[1]))

from core.config import ProviderId, get_config  # noqa: E402
from core.providers.registry import connect  # noqa: E402


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=get_args(ProviderId))
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    settings = get_config().providers.get(args.provider)
    if settings is None:
        parser.error("Configure this provider with luna setup first.")
    provider = connect(settings)
    models = await provider.list_models(refresh=args.refresh)
    if provider.warning:
        print(provider.warning, file=sys.stderr)
    for model in models:
        print(model.id)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (ValueError, RuntimeError) as error:
        sys.exit(str(error))
