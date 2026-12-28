from core.providers.base import AccountProvider
from core.providers.responses import ResponsesChatOpenAI


class OpenAIProvider(AccountProvider):
    """OpenAI account models served over the Responses API."""

    chat_model_cls = ResponsesChatOpenAI
