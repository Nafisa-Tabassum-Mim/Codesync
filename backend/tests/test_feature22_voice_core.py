import pytest

from app.services.voice_service import VoiceProblem, VoiceService


def test_voice_count_is_per_tab_and_per_room():
    service = VoiceService(maximum=2)
    assert service.join('one', 'tab1', 1, 'A')['type'] == 'voice_joined'
    assert service.join('one', 'tab2', 1, 'A')['type'] == 'voice_joined'
    assert service.join('one', 'tab3', 2, 'B')['type'] == 'voice_full'
    assert service.state('one')['count'] == 2
    assert service.state('other')['count'] == 0
    assert service.join('one', 'tab1', 1, 'A')['type'] == 'voice_joined'


def test_voice_join_reports_existing_peers():
    service = VoiceService()
    service.join('room', 'first', 1, 'One')
    response = service.join('room', 'second', 2, 'Two')
    assert {p['conn'] for p in response['state']['peers']} == {'first', 'second'}


def test_muting_and_cleanup():
    service = VoiceService()
    service.join('room', 'first', 1, 'One')
    assert service.mute('room', 'first', True)
    assert service.state('room')['peers'][0]['muted'] is True
    assert not service.mute('room', 'missing', True)
    assert not service.mute('room', 'first', 'yes')
    assert service.leave('room', 'first')
    assert not service.leave('room', 'first')
    assert service.state('room')['count'] == 0


def test_voice_signals_only_reach_joined_peers_in_the_same_room():
    service = VoiceService()
    service.join('room', 'a', 1, 'Alice')
    service.join('room', 'b', 2, 'Bob')
    service.join('other', 'c', 3, 'Carol')
    target, message = service.signal('room', 'a', 'b', {'description': {'type': 'offer', 'sdp': 'v=0'}})
    assert target == 'b'
    assert message == {'type': 'voice_signal', 'from': 'a', 'signal': {'description': {'type': 'offer', 'sdp': 'v=0'}}}
    with pytest.raises(VoiceProblem):
        service.signal('room', 'a', 'c', {'candidate': {'candidate': 'candidate:1'}})
    with pytest.raises(VoiceProblem):
        service.signal('room', 'c', 'a', {'candidate': {'candidate': 'candidate:1'}})
    with pytest.raises(VoiceProblem):
        service.signal('room', 'a', 'a', {'candidate': {'candidate': 'candidate:1'}})


def test_invalid_signals_are_rejected():
    service = VoiceService()
    service.join('r', 'a', 1, 'A')
    service.join('r', 'b', 2, 'B')
    bad = [None, {}, {'description': 'bad'}, {'description': {'type': 'pranswer', 'sdp': 'x'}},
           {'candidate': 'bad'}, {'candidate': {'candidate': 'x' * 80_000}},
           {'description': {'type': 'offer', 'sdp': 'x'}, 'candidate': {}}]
    for item in bad:
        with pytest.raises(VoiceProblem):
            service.signal('r', 'a', 'b', item)


def test_socket_mapping_removed_on_leave():
    service = VoiceService()
    socket = object()
    service.join('r', 'a', 1, 'A', socket=socket)
    assert service.socket_for('r', 'a') is socket
    service.leave('r', 'a')
    assert service.socket_for('r', 'a') is None
    assert 'r' not in service.rooms
    assert 'r' not in service.sockets
