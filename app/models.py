from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator

CategoryType = Literal["Billing", "Bug report", "Account", "Other"]
PriorityType = Literal["P1", "P2", "P3", "P4"]
SentimentType = Literal["Frustrated", "Neutral", "Positive"]
TeamType = Literal["Payments", "Engineering", "Account Support", "General Support"]

CATEGORIES: tuple[str, ...] = ("Billing", "Bug report", "Account", "Other")
PRIORITIES: tuple[str, ...] = ("P1", "P2", "P3", "P4")
SENTIMENTS: tuple[str, ...] = ("Frustrated", "Neutral", "Positive")
TEAMS: tuple[str, ...] = ("Payments", "Engineering", "Account Support", "General Support")

MAX_TICKET_CHARS = 2000


class TriageResult(BaseModel):
    """Strict schema validated against Gemini's JSON triage response."""

    category: CategoryType
    priority: PriorityType
    sentiment: SentimentType
    team: TeamType
    reply: str = Field(..., min_length=1, max_length=3000)

    @field_validator("reply")
    @classmethod
    def clean_reply(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("reply must not be empty")
        return cleaned


class SingleTicketRequest(BaseModel):
    """Payload for triaging a single pasted support ticket."""

    subject: str = Field(default="", max_length=200)
    body: str = Field(..., min_length=1, max_length=MAX_TICKET_CHARS)

    @field_validator("subject")
    @classmethod
    def strip_subject(cls, value: str) -> str:
        return value.strip()

    @field_validator("body")
    @classmethod
    def strip_and_validate_body(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Ticket text cannot be blank.")
        return cleaned

    @model_validator(mode="after")
    def validate_total_length(self) -> "SingleTicketRequest":
        combined_len = len(self.subject) + len(self.body)
        if combined_len > MAX_TICKET_CHARS:
            raise ValueError(
                f"Ticket exceeds maximum length of {MAX_TICKET_CHARS} characters "
                f"(got {combined_len})."
            )
        return self


class ReplyUpdateRequest(BaseModel):
    """Payload for editing and saving a drafted reply."""

    reply: str = Field(..., min_length=1, max_length=4000)

    @field_validator("reply")
    @classmethod
    def strip_reply(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Reply cannot be empty.")
        return cleaned


class TicketRecord(BaseModel):
    """Persisted triaged ticket returned by the API."""

    id: int
    external_id: str
    subject: str
    body: str
    category: CategoryType
    priority: PriorityType
    sentiment: SentimentType
    team: TeamType
    reply: str
    source: str
    created_at: str
    updated_at: str


class BatchTicketError(BaseModel):
    """Error entry for an individual ticket that failed during batch triage."""

    external_id: str
    subject: str
    error: str


class BatchTriageResponse(BaseModel):
    """Summary returned after processing a CSV upload or sample batch."""

    processed: list[TicketRecord]
    failed: list[BatchTicketError]
    total: int
