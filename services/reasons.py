"""Machine-readable failure reasons shared by services, traces, metrics and output."""

INVENTORY_UNAVAILABLE = "inventory_unavailable"
UNSAFE_WEATHER = "unsafe_weather"
DELIVERY_ERROR = "delivery_error"
RATE_LIMITED = "rate_limited"
TIMEOUT = "timeout"
SERVICE_UNAVAILABLE = "service_unavailable"

#: Delivery failures worth retrying (transient). Everything else is permanent.
RETRYABLE = frozenset({RATE_LIMITED, TIMEOUT, SERVICE_UNAVAILABLE})

DELIVERY_FAULTS = frozenset({DELIVERY_ERROR, RATE_LIMITED, TIMEOUT, SERVICE_UNAVAILABLE})
ALL = frozenset({INVENTORY_UNAVAILABLE, UNSAFE_WEATHER} | DELIVERY_FAULTS)


def is_retryable(code: str | None) -> bool:
    return code in RETRYABLE
