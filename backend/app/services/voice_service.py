import json
import os
from dataclasses import dataclass


VOICE_MAX_PER_ROOM = max(1, min(6, int(os.getenv('VOICE_MAX_PER_ROOM', '6'))))
MAX_VOICE_SIGNAL_BYTES = 64_000


class VoiceProblem(Exception):
    pass


@dataclass
class VoicePeer:
    conn: str
    user_id: int
    name: str
    muted: bool = False

    def public(self) -> dict:
        return {'conn': self.conn, 'name': self.name, 'muted': self.muted}


class VoiceService:
    def __init__(self, maximum: int = VOICE_MAX_PER_ROOM):
        if not 1 <= maximum <= 6:
            raise ValueError('Voice limit must be from 1 to 6')
        self.maximum = maximum
        self.rooms: dict[str, dict[str, VoicePeer]] = {}
        self.sockets: dict[str, dict[str, object]] = {}

    def state(self, slug: str) -> dict:
        peers = self.rooms.get(slug, {})
        return {
            'type': 'voice_state',
            'count': len(peers),
            'maximum': self.maximum,
            'peers': [peer.public() for peer in peers.values()],
        }

    def join(self, slug: str, conn: str, user_id: int, name: str, socket=None) -> dict:
        peers = self.rooms.setdefault(slug, {})
        if conn not in peers and len(peers) >= self.maximum:
            return {'type': 'voice_full', 'count': len(peers), 'maximum': self.maximum}
        if conn not in peers:
            peers[conn] = VoicePeer(conn, user_id, name)
        if socket is not None:
            self.sockets.setdefault(slug, {})[conn] = socket
        return {'type': 'voice_joined', 'conn': conn, 'state': self.state(slug)}

    def mute(self, slug: str, conn: str, muted: bool) -> bool:
        peer = self.rooms.get(slug, {}).get(conn)
        if peer is None or not isinstance(muted, bool):
            return False
        peer.muted = muted
        return True

    def leave(self, slug: str, conn: str) -> bool:
        peers = self.rooms.get(slug)
        if not peers or conn not in peers:
            return False
        peers.pop(conn)
        clients = self.sockets.get(slug)
        if clients is not None:
            clients.pop(conn, None)
            if not clients:
                self.sockets.pop(slug, None)
        if not peers:
            self.rooms.pop(slug, None)
        return True

    def socket_for(self, slug: str, conn: str):
        return self.sockets.get(slug, {}).get(conn)

    def signal(self, slug: str, sender: str, target: str, data: dict) -> tuple[str, dict]:
        peers = self.rooms.get(slug, {})
        if sender not in peers or not isinstance(target, str) or target not in peers or sender == target:
            raise VoiceProblem('Voice peer is not in this room')
        if not isinstance(data, dict) or len(data) != 1:
            raise VoiceProblem('Invalid voice signal')
        if 'description' in data:
            description = data['description']
            if (not isinstance(description, dict)
                    or description.get('type') not in ('offer', 'answer')
                    or not isinstance(description.get('sdp'), str)):
                raise VoiceProblem('Invalid session description')
        elif 'candidate' in data:
            candidate = data['candidate']
            if not isinstance(candidate, dict) or not isinstance(candidate.get('candidate'), str):
                raise VoiceProblem('Invalid ICE candidate')
        else:
            raise VoiceProblem('Invalid voice signal')
        if len(json.dumps(data).encode('utf-8')) > MAX_VOICE_SIGNAL_BYTES:
            raise VoiceProblem('Voice signal is too large')
        return target, {'type': 'voice_signal', 'from': sender, 'signal': data}


voice_rooms = VoiceService()
