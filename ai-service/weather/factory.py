"""Factory constructing the configured WeatherProvider with optional fallback & TTL cache."""

from __future__ import annotations

from core.config import AIServiceConfig
from core.errors import ConfigurationError
from core.logging import StructuredLogger
from weather.cache import CachingWeatherProvider
from weather.fallback import FallbackWeatherProvider
from weather.open_meteo import OpenMeteoAdapter
from weather.openweathermap import OpenWeatherMapAdapter
from weather.provider import WeatherProvider


def _make_single_provider(name: str, config: AIServiceConfig) -> WeatherProvider:
    if name == "openweathermap":
        return OpenWeatherMapAdapter(
            api_key=config.weather_api_key,
            base_url=config.weather_base_url,
            timeout_seconds=config.weather_timeout_seconds,
            max_retries=config.weather_max_retries,
        )
    if name == "open_meteo":
        return OpenMeteoAdapter(
            base_url=config.open_meteo_base_url,
            timeout_seconds=config.weather_timeout_seconds,
            max_retries=config.weather_max_retries,
        )
    raise ConfigurationError(f"Unsupported weather provider '{name}'.")


def build_weather_provider(
    config: AIServiceConfig,
    *,
    logger: StructuredLogger | None = None,
) -> WeatherProvider:
    """Build primary provider, optional fallback provider, and optional TTL cache."""
    primary = _make_single_provider(config.weather_provider, config)
    provider: WeatherProvider = primary

    fallback_name = config.weather_fallback_provider
    if fallback_name and fallback_name != "none" and fallback_name != config.weather_provider:
        fallback = _make_single_provider(fallback_name, config)
        provider = FallbackWeatherProvider([primary, fallback], logger=logger)

    if config.weather_cache_ttl_seconds > 0.0:
        provider = CachingWeatherProvider(
            provider,
            ttl_seconds=config.weather_cache_ttl_seconds,
        )

    return provider
