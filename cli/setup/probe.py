"""Offer an optional paid request with explicit consent."""

from typing import Literal

from cli.setup.connection import PROVIDER_LABELS
from cli.setup.navigation import choose
from core.providers.base import BaseProvider
from core.providers.probe import test_connection
from core.providers.registry import connect

TestChoice = Literal["test", "skip"]


async def offer_test(
    provider: BaseProvider, model_id: str, *, selected_id: TestChoice | None = None
) -> TestChoice | None:
    title = f"Test connection · {PROVIDER_LABELS[provider.settings.provider]} · {model_id}\n"
    title += "A live test may cost money. No session data will be sent."
    if selected_id == "test":
        action = await choose(
            title + "\nConnection test succeeded.",
            [("test", "Continue"), ("back", "Back")],
            selected_id,
        )
        return "test" if action == "test" else None
    error = ""
    while True:
        action = await choose(
            f"{title}\n{error}" if error else title,
            [
                ("test", "Retry" if error else "Test connection"),
                ("skip", "Skip test"),
                ("back", "Back"),
            ],
            selected_id,
        )
        if action != "test":
            return "skip" if action == "skip" else None
        connect(provider.settings)
        result = await test_connection(provider, model_id, confirmed=True)
        if result.status == "ok":
            print(result.message)
            return "test"
        selected_id = "test"
        error = result.message
