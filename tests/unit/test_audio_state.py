import pytest

from architect.audio.state import TransitionError, VoiceState, VoiceStateMachine


def test_happy_path_transitions():
    machine = VoiceStateMachine()
    for state in (
        VoiceState.LISTENING,
        VoiceState.TRANSCRIBING,
        VoiceState.THINKING,
        VoiceState.SPEAKING,
        VoiceState.IDLE,
    ):
        machine.transition(state)
    assert machine.history == [
        VoiceState.IDLE,
        VoiceState.LISTENING,
        VoiceState.TRANSCRIBING,
        VoiceState.THINKING,
        VoiceState.SPEAKING,
        VoiceState.IDLE,
    ]


def test_interrupt_then_listen_again():
    machine = VoiceStateMachine()
    machine.transition(VoiceState.LISTENING)
    machine.transition(VoiceState.TRANSCRIBING)
    machine.transition(VoiceState.THINKING)
    machine.transition(VoiceState.INTERRUPTED)
    machine.transition(VoiceState.LISTENING)
    assert machine.state is VoiceState.LISTENING


def test_illegal_transition_raises():
    machine = VoiceStateMachine()
    with pytest.raises(TransitionError):
        machine.transition(VoiceState.TRANSCRIBING)


def test_same_state_is_a_noop():
    machine = VoiceStateMachine()
    machine.transition(VoiceState.IDLE)
    assert machine.history == [VoiceState.IDLE]


def test_on_change_callback_receives_new_state():
    seen: list[VoiceState] = []
    machine = VoiceStateMachine(on_change=seen.append)
    machine.transition(VoiceState.LISTENING)
    assert seen == [VoiceState.LISTENING]


def test_fifty_rapid_interrupt_cycles_do_not_deadlock():
    machine = VoiceStateMachine()
    for _ in range(50):
        machine.transition(VoiceState.LISTENING)
        machine.transition(VoiceState.TRANSCRIBING)
        machine.transition(VoiceState.THINKING)
        machine.transition(VoiceState.SPEAKING)
        machine.transition(VoiceState.INTERRUPTED)
        machine.transition(VoiceState.LISTENING)
        machine.transition(VoiceState.IDLE)
    assert machine.state is VoiceState.IDLE
    assert len(machine.history) == 1 + 50 * 7
