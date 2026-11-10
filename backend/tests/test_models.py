from app.models import Analysis, Conversation, ConversationMessage, DataColumn, Dataset


def _make_ready_dataset(db_session) -> Dataset:
    dataset = Dataset(
        name="Sales Data",
        original_filename="sales_data.csv",
        source_type="csv",
        table_name="souly_dataset_abc123",
        row_count=100,
        column_count=2,
        status="ready",
    )
    db_session.add(dataset)
    db_session.flush()
    return dataset


def test_create_dataset_with_columns(db_session):
    dataset = _make_ready_dataset(db_session)

    col = DataColumn(
        dataset_id=dataset.id,
        column_name="revenue",
        detected_type="numeric",
        nullable=True,
        null_count=1,
        unique_count=42,
        sample_values=[100.5, 200.0, 300.25],
    )
    db_session.add(col)
    db_session.commit()

    fetched = db_session.get(Dataset, dataset.id)
    assert fetched is not None
    assert fetched.status == "ready"
    assert len(fetched.columns) == 1
    assert fetched.columns[0].column_name == "revenue"
    assert fetched.columns[0].sample_values == [100.5, 200.0, 300.25]


def test_create_analysis_linked_to_dataset(db_session):
    dataset = _make_ready_dataset(db_session)

    analysis = Analysis(
        dataset_id=dataset.id,
        user_question="What was total revenue?",
        generated_sql="SELECT SUM(revenue) FROM souly_dataset_abc123",
        analysis_type="kpi",
        execution_status="completed",
        result_metadata={"total": 12345.67},
    )
    db_session.add(analysis)
    db_session.commit()

    fetched = db_session.get(Dataset, dataset.id)
    assert len(fetched.analyses) == 1
    assert fetched.analyses[0].analysis_type == "kpi"
    assert fetched.analyses[0].result_metadata == {"total": 12345.67}


def test_conversation_with_messages_and_analysis_link(db_session):
    dataset = _make_ready_dataset(db_session)
    analysis = Analysis(
        dataset_id=dataset.id,
        user_question="Which region generated the most revenue?",
        execution_status="completed",
    )
    db_session.add(analysis)
    db_session.flush()

    conversation = Conversation(dataset_id=dataset.id, title="Revenue by region")
    db_session.add(conversation)
    db_session.flush()

    user_msg = ConversationMessage(conversation_id=conversation.id, role="user", content="Which region generated the most revenue?")
    assistant_msg = ConversationMessage(
        conversation_id=conversation.id,
        role="assistant",
        content="North generated $12.4M.",
        analysis_id=analysis.id,
    )
    db_session.add_all([user_msg, assistant_msg])
    db_session.commit()

    fetched = db_session.get(Conversation, conversation.id)
    assert len(fetched.messages) == 2
    assert fetched.messages[1].analysis_id == analysis.id
    assert fetched.messages[1].analysis.user_question == "Which region generated the most revenue?"

    # dataset -> conversations relationship works from the other side too
    fetched_dataset = db_session.get(Dataset, dataset.id)
    assert len(fetched_dataset.conversations) == 1


def test_deleting_dataset_cascades_to_dependents(db_session):
    dataset = _make_ready_dataset(db_session)

    col = DataColumn(dataset_id=dataset.id, column_name="revenue", detected_type="numeric", nullable=True)
    analysis = Analysis(dataset_id=dataset.id, user_question="Total revenue?", execution_status="completed")
    db_session.add_all([col, analysis])
    db_session.flush()

    conversation = Conversation(dataset_id=dataset.id, title="Thread")
    db_session.add(conversation)
    db_session.flush()

    message = ConversationMessage(conversation_id=conversation.id, role="user", content="hi", analysis_id=analysis.id)
    db_session.add(message)
    db_session.commit()

    dataset_id, column_id, analysis_id, conversation_id, message_id = (
        dataset.id,
        col.id,
        analysis.id,
        conversation.id,
        message.id,
    )

    db_session.delete(dataset)
    db_session.commit()

    assert db_session.get(Dataset, dataset_id) is None
    assert db_session.get(DataColumn, column_id) is None
    assert db_session.get(Analysis, analysis_id) is None
    assert db_session.get(Conversation, conversation_id) is None
    # The message's conversation was cascade-deleted, so the message goes with it.
    assert db_session.get(ConversationMessage, message_id) is None


def test_deleting_analysis_nulls_out_message_reference_instead_of_deleting_message(db_session):
    dataset = _make_ready_dataset(db_session)
    analysis = Analysis(dataset_id=dataset.id, user_question="Total revenue?", execution_status="completed")
    db_session.add(analysis)
    db_session.flush()

    conversation = Conversation(dataset_id=dataset.id, title="Thread")
    db_session.add(conversation)
    db_session.flush()

    message = ConversationMessage(conversation_id=conversation.id, role="assistant", content="$1M", analysis_id=analysis.id)
    db_session.add(message)
    db_session.commit()

    db_session.delete(analysis)
    db_session.commit()

    db_session.expire_all()
    fetched_message = db_session.get(ConversationMessage, message.id)
    assert fetched_message is not None
    assert fetched_message.analysis_id is None
