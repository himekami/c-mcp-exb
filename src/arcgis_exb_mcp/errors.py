"""Structured errors for MCP tools."""


class GuardrailViolation(Exception):
    """Policy violation; safe to expose reason to the LLM."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)

    def to_dict(self) -> dict:
        return {"error": "GUARDRAIL_VIOLATION", "code": self.code, "message": self.message}


class SessionError(Exception):
    """Session state error."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)