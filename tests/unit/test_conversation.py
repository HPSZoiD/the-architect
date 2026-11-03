from architect.brain.conversation import ConversationState, estimate_tokens


def test_messages_start_with_system_prompt():
    state = ConversationState(system_prompt="SYS")
    state.add_user("hello")
    messages = state.messages()
    assert messages[0] == {"role": "system", "content": "SYS"}
    assert messages[1]["role"] == "user"


def test_assistant_tool_calls_are_recorded():
    state = ConversationState(system_prompt="SYS")
    state.add_user("go")
    state.add_assistant(
        "calling",
        tool_calls=[
            {"id": "1", "type": "function", "function": {"name": "echo", "arguments": "{}"}}
        ],
    )
    state.add_tool_result("1", "ok")
    assert state.history[1]["tool_calls"][0]["function"]["name"] == "echo"
    assert state.history[2] == {"role": "tool", "tool_call_id": "1", "content": "ok"}


def test_reset_clears_history_but_keeps_system():
    state = ConversationState(system_prompt="SYS")
    state.add_user("hello")
    state.reset()
    assert state.history == []
    assert state.messages() == [{"role": "system", "content": "SYS"}]


def test_oldest_turn_is_trimmed_first():
    state = ConversationState(system_prompt="SYS", token_budget=120)
    state.add_user("a" * 200)
    state.add_assistant("b" * 200)
    state.add_user("c" * 200)
    assert state.history[0]["content"] == "c" * 200
    assert state.history[-1]["role"] == "user"


def test_single_current_turn_is_not_dropped():
    state = ConversationState(system_prompt="SYS", token_budget=10)
    state.add_user("a" * 200)
    assert len(state.history) == 1
    assert state.messages()[0]["role"] == "system"


def test_estimate_tokens_is_stable():
    assert estimate_tokens("") == 1
    assert estimate_tokens("abcd") == 1
    assert estimate_tokens("a" * 400) == 100


def test_anchor_temporal_prompt_updates_live():
    import datetime as dt

    prompt = (
        "Instructions.\nCurrent Date & Time: Tuesday, November 03, 2026, 11:59 PM\n"
        "Current Day of Week: Tuesday\nEnd of instructions."
    )
    state = ConversationState(system_prompt=prompt)
    messages = state.messages()
    sys_content = messages[0]["content"]
    assert "Current Date & Time:" in sys_content
    assert "Current Day of Week:" in sys_content

    # Call with simulated next day
    from architect.brain.conversation import anchor_temporal_prompt

    next_day = dt.datetime(2026, 11, 4, 0, 15, tzinfo=dt.UTC)
    anchored = anchor_temporal_prompt(prompt, now=next_day)
    assert "Wednesday, November 04, 2026, 12:15 AM" in anchored
    assert "Current Day of Week: Wednesday" in anchored
