import { useCallback, useEffect, useRef, useState } from 'react'
import { Mic, MicOff, PhoneOff } from 'lucide-react'
import { normalizeVoiceState, otherVoicePeers, voiceIsFull, voiceSignal } from './voiceProtocol.js'

const EMPTY_VOICE = normalizeVoiceState(null)
const ICE_SERVERS = [{ urls: 'stun:stun.l.google.com:19302' }]

export default function VoiceChat({ status, socket }) {
  const [voice, setVoice] = useState(EMPTY_VOICE)
  const [joined, setJoined] = useState(false)
  const [muted, setMuted] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const streamRef = useRef(null)
  const peersRef = useRef(new Map())
  const audiosRef = useRef(new Map())
  const candidatesRef = useRef(new Map())
  const myConnRef = useRef(null)
  const joinedRef = useRef(false)
  const requestRef = useRef(0)
  const sendRef = useRef(null)
  const audioHostRef = useRef(null)

  useEffect(() => {
    sendRef.current = socket?.sendRoomEvent ?? null
  }, [socket])
  const send = useCallback((message) => sendRef.current?.(message), [])

  const removePeer = useCallback((conn) => {
    const peer = peersRef.current.get(conn)
    if (peer) {
      peer.onicecandidate = null
      peer.ontrack = null
      peer.onconnectionstatechange = null
      peer.close()
      peersRef.current.delete(conn)
    }
    const audio = audiosRef.current.get(conn)
    if (audio) {
      audio.pause()
      audio.srcObject = null
      audio.remove()
      audiosRef.current.delete(conn)
    }
    candidatesRef.current.delete(conn)
  }, [])

  const stopVoice = useCallback((tellServer) => {
    requestRef.current += 1
    if (tellServer && joinedRef.current) send({ type: 'voice_leave' })
    joinedRef.current = false
    myConnRef.current = null
    for (const conn of [...peersRef.current.keys()]) removePeer(conn)
    const stream = streamRef.current
    streamRef.current = null
    stream?.getTracks().forEach((track) => track.stop())
    setJoined(false)
    setMuted(false)
    setPending(false)
  }, [removePeer, send])

  const getPeer = useCallback((conn) => {
    const current = peersRef.current.get(conn)
    if (current) return current
    if (!streamRef.current) throw new Error('Microphone is not active')
    const pc = new RTCPeerConnection({ iceServers: ICE_SERVERS })
    peersRef.current.set(conn, pc)
    for (const track of streamRef.current.getTracks()) pc.addTrack(track, streamRef.current)
    pc.onicecandidate = ({ candidate }) => {
      if (candidate && joinedRef.current) {
        send(voiceSignal(conn, { candidate: candidate.toJSON() }))
      }
    }
    pc.ontrack = ({ streams, track }) => {
      let audio = audiosRef.current.get(conn)
      if (!audio) {
        audio = document.createElement('audio')
        audio.autoplay = true
        audio.playsInline = true
        audioHostRef.current?.appendChild(audio)
        audiosRef.current.set(conn, audio)
      }
      audio.srcObject = streams[0] ?? new MediaStream([track])
      audio.play().catch(() => setError('Sound blocked by browser. Click Enable sound.'))
    }
    pc.onconnectionstatechange = () => {
      if (pc.connectionState === 'failed' && joinedRef.current) {
        setError('Voice connection failed. Rejoin voice to try again.')
        stopVoice(true)
      }
    }
    return pc
  }, [send, stopVoice])

  const flushCandidates = useCallback(async (conn, pc) => {
    const queued = candidatesRef.current.get(conn) ?? []
    candidatesRef.current.delete(conn)
    for (const candidate of queued) await pc.addIceCandidate(candidate)
  }, [])

  const onJoined = useCallback(async (message) => {
    if (!streamRef.current || joinedRef.current) return
    myConnRef.current = message.conn
    joinedRef.current = true
    setJoined(true)
    setPending(false)
    setError('')
    const state = normalizeVoiceState(message.state)
    setVoice(state)
    for (const remote of otherVoicePeers(state, message.conn)) {
      try {
        const pc = getPeer(remote.conn)
        await pc.setLocalDescription(await pc.createOffer())
        if (joinedRef.current) send(voiceSignal(remote.conn, { description: pc.localDescription.toJSON() }))
      } catch {
        setError('Could not start a voice connection. Please try rejoining.')
        stopVoice(true)
        return
      }
    }
  }, [getPeer, send, stopVoice])

  const onSignal = useCallback(async (message) => {
    if (!joinedRef.current || !streamRef.current || typeof message?.from !== 'string') return
    const conn = message.from
    const signal = message.signal
    if (!signal || typeof signal !== 'object') return
    try {
      const pc = getPeer(conn)
      if (signal.description) {
        await pc.setRemoteDescription(signal.description)
        await flushCandidates(conn, pc)
        if (signal.description.type === 'offer') {
          await pc.setLocalDescription(await pc.createAnswer())
          if (joinedRef.current) send(voiceSignal(conn, { description: pc.localDescription.toJSON() }))
        }
      } else if (signal.candidate) {
        if (pc.remoteDescription) await pc.addIceCandidate(signal.candidate)
        else {
          const existing = candidatesRef.current.get(conn) ?? []
          existing.push(signal.candidate)
          candidatesRef.current.set(conn, existing)
        }
      }
    } catch {
      setError('Voice connection could not be established. Leave and rejoin to retry.')
      removePeer(conn)
    }
  }, [flushCandidates, getPeer, removePeer, send])

  useEffect(() => {
    if (!socket?.subscribeRoomEvent) return undefined
    const unsubscribe = [
      socket.subscribeRoomEvent('voice_state', (message) => {
        const state = normalizeVoiceState(message)
        setVoice(state)
        if (joinedRef.current) {
          if (!state.peers.some((peer) => peer.conn === myConnRef.current)) {
            stopVoice(false)
          } else {
            const active = new Set(state.peers.map((peer) => peer.conn))
            for (const conn of [...peersRef.current.keys()]) {
              if (!active.has(conn)) removePeer(conn)
            }
          }
        }
      }),
      socket.subscribeRoomEvent('voice_joined', (message) => { void onJoined(message) }),
      socket.subscribeRoomEvent('voice_full', (message) => {
        stopVoice(false)
        setError(`Voice is full (${message.count ?? 6}/${message.maximum ?? 6}). You can still chat.`)
      }),
      socket.subscribeRoomEvent('voice_signal', (message) => { void onSignal(message) }),
    ]
    send({ type: 'voice_state_request' })
    return () => unsubscribe.forEach((unsubscribeEvent) => unsubscribeEvent())
  }, [socket, onJoined, onSignal, removePeer, stopVoice, send])

  useEffect(() => {
    if (status === 'live') return undefined
    const task = setTimeout(() => stopVoice(false), 0)
    return () => clearTimeout(task)
  }, [status, stopVoice])

  useEffect(() => () => stopVoice(true), [stopVoice])

  const joinVoice = async () => {
    if (status !== 'live' || !socket?.sendRoomEvent || joinedRef.current || pending) return
    if (!navigator.mediaDevices?.getUserMedia || typeof RTCPeerConnection === 'undefined') {
      setError('Voice requires Chrome/Brave on localhost or HTTPS.')
      return
    }
    setError('')
    setPending(true)
    const requestId = ++requestRef.current
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      })
      if (requestId !== requestRef.current || status !== 'live') {
        stream.getTracks().forEach((track) => track.stop())
        setPending(false)
        return
      }
      streamRef.current = stream
      send({ type: 'voice_join' })
    } catch {
      setPending(false)
      setError('Microphone permission denied or no microphone found.')
    }
  }

  const toggleMute = () => {
    if (!streamRef.current || !joinedRef.current) return
    const nextMuted = !muted
    streamRef.current.getAudioTracks().forEach((track) => { track.enabled = !nextMuted })
    setMuted(nextMuted)
    send({ type: 'voice_mute', muted: nextMuted })
  }

  const enableSound = () => {
    Promise.all([...audiosRef.current.values()].map((audio) => audio.play()))
      .then(() => setError(''))
      .catch(() => setError('Browser is still blocking audio playback.'))
  }

  const participants = voice.peers.map((peer) => `${peer.name}${peer.muted ? ' (muted)' : ''}`).join(', ')
  return (
    <div className="flex items-center gap-1.5" title={participants || 'Nobody in voice'}>
      {!joined && (
        <button type="button" onClick={joinVoice} disabled={status !== 'live' || pending || voiceIsFull(voice)}
          className="rounded-lg border border-white/15 px-3 py-2 text-xs text-gray-200 hover:border-orange-400/50 disabled:opacity-40">
          <Mic size={14} className="mr-1 inline" />
          {pending ? 'Joining...' : `Join voice · ${voice.count}/${voice.maximum}`}
        </button>
      )}
      {joined && (
        <>
          <span className="px-1 text-xs text-emerald-300" title={participants}>{voice.count}/{voice.maximum} in voice</span>
          <button type="button" onClick={toggleMute}
            className="rounded-lg border border-white/15 px-2 py-2 text-xs text-gray-200" title={muted ? 'Unmute' : 'Mute'}>
            {muted ? <MicOff size={15} /> : <Mic size={15} />}
          </button>
          <button type="button" onClick={() => stopVoice(true)}
            className="rounded-lg border border-red-400/30 px-2 py-2 text-xs text-red-300" title="Leave voice">
            <PhoneOff size={15} />
          </button>
        </>
      )}
      {error && (
        <div className="absolute right-4 top-16 z-50 max-w-sm rounded-lg border border-orange-400/30 bg-[#171521] px-3 py-2 text-xs text-orange-200 shadow-lg">
          <span>{error}</span>
          {error.includes('Sound blocked') && (
            <button type="button" onClick={enableSound} className="ml-2 underline">Enable sound</button>
          )}
          <button type="button" onClick={() => setError('')} className="ml-2 text-gray-400">Dismiss</button>
        </div>
      )}
      <div ref={audioHostRef} className="hidden" aria-hidden="true" />
    </div>
  )
}
