"""User-facing run texts shared by the stream and the persisted messages."""


def failure_text(message: str, code: str, refunded: bool = True, charged: bool = True) -> str:
    """Safe failure message: includes the error code and what happens to the credit."""
    if not charged:
        return f"{message} ({code}) No credit was charged."
    if refunded:
        return f"{message} ({code}) Your credit has been refunded."
    return f"{message} ({code}) Your credit will be refunded when the service recovers."
