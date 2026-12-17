"""Offer an optional paid request with explicit consent."""

from cli.setup.connection import PROVIDER_LABELS
from cli.setup.navigation import choose
from core.providers.base import BaseProvider
from core.providers.probe import test_connection
from core.providers.registry import connect


async def offer_test(provider: BaseProvider, model_id: str) -> bool:
    title = f"Test connection · {PROVIDER_LABELS[provider.settings.provider]} · {model_id}\n"
    title += "A live test may cost money. No session data will be sent."
    error = ""
    while True:
        action = await choose(
            f"{title}\n{error}" if error else title,
            [
                ("test", "Retry" if error else "Test connection"),
                ("skip", "Skip test"),
                ("back", "Back"),
            ],
        )
        if action != "test":
            return action == "skip"
        connect(provider.settings)
        result = await test_connection(provider, model_id, confirmed=True)
        if result.status == "ok":
            print(result.message)
            return True
        error = result.message
