from collections.abc import Sequence
from typing import Any

from langchain_core.language_models import LanguageModelInput
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_openai import ChatOpenAI

from core.providers.base import AccountProvider


class ResponsesChatOpenAI(ChatOpenAI):
    def bind_tools(
        self, tools: Sequence[Any], **kwargs: Any
    ) -> Runnable[LanguageModelInput, AIMessage]:
        # Responses may otherwise promote optional arguments to required ones.
        # Leave structured output and preformatted provider schemas untouched.
        if (
            self.use_responses_api
            and kwargs.get("response_format") is None
            and tools
            and all(isinstance(tool, BaseTool) for tool in tools)
        ):
            kwargs.setdefault("strict", False)
        return super().bind_tools(tools, **kwargs)


class OpenAIProvider(AccountProvider):
    """OpenAI account models served over the Responses API."""

    chat_model_cls = ResponsesChatOpenAI
