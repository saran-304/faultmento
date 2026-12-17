"""Dependency providers. Tests override get_hindsight / get_llm with fakes."""
from functools import lru_cache

from .config import get_settings
from .services.hindsight_service import HindsightService
from .services.llm_service import GroqLLM


@lru_cache
def _hindsight() -> HindsightService:
    return HindsightService(get_settings())


@lru_cache
def _llm() -> GroqLLM:
    return GroqLLM(get_settings())


def get_hindsight():
    return _hindsight()


def get_llm():
    return _llm()
