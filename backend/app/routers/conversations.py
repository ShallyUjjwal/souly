import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.ai.provider import AIProvider, get_ai_provider
from app.agent.analyst import start_investigation
from app.agent.schemas import AgentResponse
from app.conversations.schemas import (
    ConversationCreateRequest,
    ConversationMessageRequest,
    ConversationMessageTurnResponse,
    ConversationResponse,
    ConversationSummaryResponse,
    ConversationUpdateRequest,
    InvestigationRequest,
    MessageResponse,
)
from app.authorization import (
    assert_dataset_access,
    current_guest_session_id,
    current_workspace_id,
    require_workspace_access,
)
from app.conversations.service import ConversationService
from app.dependencies import get_db, require_api_key

router = APIRouter(
    prefix="/conversations",
    tags=["conversations"],
    dependencies=[Depends(require_api_key), Depends(require_workspace_access)],
)


def _to_detail(conversation, messages) -> ConversationResponse:
    return ConversationResponse(
        id=conversation.id,
        dataset_id=conversation.dataset_id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=[
            MessageResponse(
                id=m.id,
                role=m.role,
                content=m.content,
                analysis_id=m.analysis_id,
                created_at=m.created_at,
            )
            for m in messages
        ],
    )


@router.post("", response_model=ConversationResponse, status_code=201)
def create_conversation(
    payload: ConversationCreateRequest,
    db: Session = Depends(get_db),
) -> ConversationResponse:
    """Creates a conversation scoped to an existing dataset. The client never
    names a table; the dataset is resolved server-side by id."""
    assert_dataset_access(db, payload.dataset_id, "editor")
    service = ConversationService(db)
    conversation = service.create_conversation(payload.dataset_id, payload.title)
    return _to_detail(conversation, [])


@router.get("", response_model=list[ConversationSummaryResponse])
def list_conversations(db: Session = Depends(get_db)) -> list[ConversationSummaryResponse]:
    service = ConversationService(db)
    return [
        ConversationSummaryResponse(
            id=c.id,
            dataset_id=c.dataset_id,
            title=c.title,
            created_at=c.created_at,
            updated_at=c.updated_at,
            message_count=count,
        )
        for c, count in service.list_conversations(
            workspace_id=current_workspace_id(),
            guest_session_id=current_guest_session_id(),
        )
    ]


@router.get("/{conversation_id}", response_model=ConversationResponse)
def get_conversation(
    conversation_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> ConversationResponse:
    """Full history. Raw SQL/result payloads stay with the linked Analyses --
    messages carry only content and the analysis pointer."""
    service = ConversationService(db)
    conversation = service.get_conversation(conversation_id)
    return _to_detail(conversation, service.get_messages(conversation_id))


@router.patch("/{conversation_id}", response_model=ConversationResponse)
def rename_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationUpdateRequest,
    db: Session = Depends(get_db),
) -> ConversationResponse:
    """Renames a conversation. Router-level require_workspace_access already
    demands editor role on the conversation's workspace for non-GET methods."""
    service = ConversationService(db)
    conversation = service.rename_conversation(conversation_id, payload.title)
    return _to_detail(conversation, service.get_messages(conversation_id))


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> None:
    """Deletes the conversation and its messages (analyses themselves remain --
    they are the dataset's auditable analytical history)."""
    service = ConversationService(db)
    service.delete_conversation(conversation_id)


@router.post("/{conversation_id}/investigations", response_model=AgentResponse, status_code=201)
async def start_investigation_endpoint(
    conversation_id: uuid.UUID,
    payload: InvestigationRequest,
    db: Session = Depends(get_db),
    provider: AIProvider = Depends(get_ai_provider),
) -> AgentResponse:
    """A bounded agentic investigation for a complex question. The agent
    orchestrates multiple analytical steps, but EVERY step is the existing
    Planner -> Generator -> Validator -> Executor pipeline against the
    conversation's own dataset -- the agent cannot touch SQL or switch
    datasets, and the loop is capped by MAX_AGENT_STEPS."""
    from app.conversations.service import ConversationService

    service = ConversationService(db)
    conversation = service.get_conversation(conversation_id)
    return await start_investigation(
        db=db,
        provider=provider,
        dataset_id=conversation.dataset_id,
        question=payload.question,
        conversation_id=conversation.id,
    )


@router.post("/{conversation_id}/messages", response_model=ConversationMessageTurnResponse, status_code=201)
async def post_message(
    conversation_id: uuid.UUID,
    payload: ConversationMessageRequest,
    db: Session = Depends(get_db),
    provider: AIProvider = Depends(get_ai_provider),
) -> ConversationMessageTurnResponse:
    """One conversational turn: the user question is answered through the SAME
    verified analysis pipeline as /analysis/query, with conversation context
    (bounded, untrusted-marked) and deterministic reference resolution. When
    clarification is needed, no analysis runs and none is fabricated."""
    service = ConversationService(db, provider)
    return await service.handle_message(conversation_id, payload.content)
