export function normalizeVoiceState(data) {
  const maximum = Number.isInteger(data?.maximum) && data.maximum >= 1 && data.maximum <= 6
    ? data.maximum : 6
  const peers = Array.isArray(data?.peers)
    ? data.peers.filter((peer) => peer && typeof peer.conn === 'string'
      && typeof peer.name === 'string').map((peer) => ({
        conn: peer.conn, name: peer.name, muted: peer.muted === true,
      })) : []
  return { count: peers.length, maximum, peers }
}

export function otherVoicePeers(state, myConn) {
  return state.peers.filter((peer) => peer.conn !== myConn)
}

export function voiceIsFull(state) {
  return state.count >= state.maximum
}

export function voiceSignal(to, signal) {
  return { type: 'voice_signal', to, signal }
}
