"""User-facing run texts shared by the stream and the persisted messages."""


def failure_text(message: str, code: str) -> str:
    """Safe failure message: includes the error code and says the credit was refunded."""
    return f"{message} ({code}) Your credit has been refunded."
