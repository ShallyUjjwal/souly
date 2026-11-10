from pydantic import BaseModel


class SQLValidationResult(BaseModel):
    valid: bool
    reason: str | None = None
    normalized_sql: str | None = None
    referenced_tables: list[str] = []
    validation_errors: list[str] = []
