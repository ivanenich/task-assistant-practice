class TaskAssistantError(Exception):
    """Base application exception."""


class DraftClarificationError(TaskAssistantError):
    """Raised when the draft cannot be built without user clarification."""


class DeadlineParseError(TaskAssistantError):
    """Raised when the deadline cannot be parsed into a future datetime."""


class EmployeeDirectoryError(TaskAssistantError):
    """Raised when the employee directory is invalid or unavailable."""


class ExternalServiceError(TaskAssistantError):
    """Raised when an external integration call fails."""


class TaskLimitReachedError(TaskAssistantError):
    """Raised when the active-task limit is reached."""


class TaskNotFoundError(TaskAssistantError):
    """Raised when the requested task does not exist."""

