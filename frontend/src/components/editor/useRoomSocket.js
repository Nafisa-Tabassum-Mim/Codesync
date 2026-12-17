import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Awareness,
  applyAwarenessUpdate,
  encodeAwarenessUpdate,
  removeAwarenessStates,
} from 'y-protocols/awareness'
import { IndexeddbPersistence } from 'y-indexeddb'
import * as Y from 'yjs'
import { FILE_NAMES } from './constants.js'
import {
  deleteRecoveredEdits,
  downloadRecoveredZip,
  getKnownGeneration,
  hasUnsyncedEdits,
  saveRecoveredEdits,
  setKnownGeneration,
  setUnsyncedEdits,
} from './recoveredEdits.js'
import { createSocketListeners } from './socketListeners.js'

const RETRY_MS = 2000
const LOCAL_LOAD_TIMEOUT_MS = 1500 // browser storage blocked: carry on online-only
const DENIED_CODES = [4401, 4403, 4404, 4409]
const REMOTE = 'remote' // origin tag: "this change came from the server"

// Connection status (Feature 9):
//   connecting    first connection to the room
//   online        connected, catching up with the server
//   live          connected and caught up ("Synced")
//   reconnecting  the connection dropped; trying again every 2 seconds
//   offline       the browser has no internet; edits are kept on this device
//   denied        no access to this room

const toBase64 = (bytes) => {
  let s = ''
  for (const b of bytes) s += String.fromCharCode(b)
  return btoa(s)
}
const fromBase64 = (str) => Uint8Array.from(atob(str), (c) => c.charCodeAt(0))

// names and colors come from other users' browsers, so never trust them in CSS
const SAFE_COLOR = /^#[0-9a-f]{6}$/i
const cssString = (s) =>
  String(s).slice(0, 40).replace(/[\\"]/g, '\\$&').replace(/[\r\n\f]/g, ' ')

// the rules that color one remote user's selection and cursor label
export function cursorCss(clientId, user) {
  const color = SAFE_COLOR.test(user.color) ? user.color : '#f97316'
  const name = cssString(user.name || 'Guest')
  return `
.yRemoteSelection-${clientId} { background-color: ${color}40; }
.yRemoteSelectionHead-${clientId} { position: absolute; border-left: 2px solid ${color}; height: 100%; box-sizing: border-box; }
.yRemoteSelectionHead-${clientId}::after { content: "${name}"; position: absolute; top: -1.5em; left: -2px; padding: 1px 6px; border-radius: 4px 4px 4px 0; background: ${color}; color: #0b0d17; font-size: 11px; font-weight: 600; line-height: 1.4; white-space: nowrap; pointer-events: none; z-index: 20; }
`
}

export function useRoomSocket(slug, { onOutput, seed } = {}) {
  const ydoc = useMemo(() => new Y.Doc(), [slug]) // eslint-disable-line react-hooks/exhaustive-deps
  const socketRef = useRef(null)
  const awarenessRef = useRef(null) // read by the editor when it mounts
  const onOutputRef = useRef(onOutput)
  const seedRef = useRef(seed)
  const [status, setStatus] = useState('connecting')
  const [presence, setPresence] = useState({ count: 0, users: [] })
  // other features (chat, voice, line comments) listen to the socket through this
  const listeners = useMemo(() => createSocketListeners(), [])

  useEffect(() => {
    onOutputRef.current = onOutput
    seedRef.current = seed
  })

  // local edits -> server
  useEffect(() => {
    const onUpdate = (update, origin) => {
      if (origin === REMOTE) return
      const ws = socketRef.current
      if (ws && ws.readyState === WebSocket.OPEN) ws.send(update)
      // typed while not connected: only this browser has it for now
      // (not the saved copy that y-indexeddb loads back on page load)
      else if (!(origin instanceof IndexeddbPersistence)) setUnsyncedEdits(slug, true)
    }
    ydoc.on('update', onUpdate)
    return () => ydoc.off('update', onUpdate)
  }, [ydoc, slug])

  useEffect(() => {
    if (!slug) return
    let closed = false
    let denied = false
    let wasLive = false // tells a first connection apart from a reconnection
    let started = false // true once the saved copy is loaded and we first connect
    let retryTimer = null

    // ---- offline editing (Feature 9): keep the room's document in this browser
    // (IndexedDB), so edits survive a refresh and going offline, and are sent to
    // the server when the connection comes back.
    let persistence = null
    try {
      persistence = new IndexeddbPersistence(`codesync-room-${slug}`, ydoc)
    } catch {
      persistence = null // no browser storage (e.g. blocked): work online only
    }

    // ---- live cursors: Yjs awareness, relayed through the same socket
    const awareness = new Awareness(ydoc)
    awarenessRef.current = awareness

    const sendAwareness = (clients) => {
      const ws = socketRef.current
      if (!ws || ws.readyState !== WebSocket.OPEN || clients.length === 0) return
      const update = toBase64(encodeAwarenessUpdate(awareness, clients))
      ws.send(JSON.stringify({ type: 'awareness', update }))
    }
    const onAwarenessUpdate = ({ added, updated, removed }, origin) => {
      if (origin === REMOTE) return // do not echo what we just received
      sendAwareness([...added, ...updated, ...removed])
    }
    awareness.on('update', onAwarenessUpdate)

    // one <style> tag holds the color + name label of every remote cursor
    const styleEl = document.createElement('style')
    document.head.appendChild(styleEl)
    const refreshStyles = () => {
      let css = ''
      const localFileId = awareness.getLocalState()?.fileId ?? null
      awareness.getStates().forEach((state, id) => {
        if (id === ydoc.clientID || !state.user) return
        if ((state.fileId ?? null) === localFileId) {
          css += cursorCss(id, state.user)
        } else {
          css += `.yRemoteSelection-${id}, .yRemoteSelectionHead-${id} { display: none !important; }`
        }
      })
      styleEl.textContent = css
    }
    awareness.on('change', refreshStyles)

    const connect = () => {
      if (closed || denied) return
      if (!navigator.onLine) {
        setStatus('offline') // the 'online' event below reconnects
        return
      }
      setStatus(wasLive ? 'reconnecting' : 'connecting')
      const proto = location.protocol === 'https:' ? 'wss' : 'ws'
      const ws = new WebSocket(`${proto}://${location.host}/api/ws/rooms/${slug}`)
      ws.binaryType = 'arraybuffer'
      socketRef.current = ws

      // our copy is sent after 'init', once we know it may be merged (see below)
      ws.onopen = () => setStatus('online')

      ws.onmessage = (event) => {
        if (typeof event.data !== 'string') {
          Y.applyUpdate(ydoc, new Uint8Array(event.data), REMOTE)
          return
        }
        let msg
        try {
          msg = JSON.parse(event.data)
        } catch {
          return
        }
        if (!msg || typeof msg !== 'object') return
        listeners.emit(msg)

        if (msg.type === 'init') {
          // The generation changes only when a version is restored. Another one
          // than ours means the room was restored while we were away: our copy
          // is older than the restore and must not be merged back into it.
          const known = getKnownGeneration(slug)
          if (known && msg.generation && known !== msg.generation) {
            dropLocalCopy(msg.generation, hasUnsyncedEdits(slug))
            return
          }
          if (msg.generation) setKnownGeneration(slug, msg.generation)
          // push everything we have (covers edits made while offline or before a
          // server restart); Yjs merges it with what others typed meanwhile
          ws.send(Y.encodeStateAsUpdate(ydoc))
          // the server tells us our own name and color for our cursor label
          if (msg.you) {
            awareness.setLocalState({ ...(awareness.getLocalState() ?? {}), user: msg.you })
          }
        } else if (msg.type === 'synced') {
          wasLive = true
          setStatus('live')
          setUnsyncedEdits(slug, false) // our copy went out right after 'init'
          // brand-new room: ask the server to seed the starter code (it ignores duplicates)
          const s = seedRef.current
          if (s && !ydoc.getMap('meta').get('language')) {
            ws.send(JSON.stringify({ type: 'seed', language: s.language, snippet: s.snippet }))
          }
          sendAwareness([ydoc.clientID])
        } else if (msg.type === 'presence') {
          setPresence({ count: msg.count, users: msg.users })
          // someone joined or left: send our cursor again so newcomers see it at once
          sendAwareness([ydoc.clientID])
        } else if (msg.type === 'awareness') {
          try {
            applyAwarenessUpdate(awareness, fromBase64(msg.update), REMOTE)
          } catch {
            // ignore a malformed update
          }
        } else if (msg.type === 'left') {
          const gone = []
          awareness.getStates().forEach((state, id) => {
            if (id !== ydoc.clientID && state.user?.conn === msg.conn) gone.push(id)
          })
          if (gone.length) removeAwarenessStates(awareness, gone, REMOTE)
        } else if (msg.type === 'version_restored') {
          // we were online, so the server already has everything we typed
          dropLocalCopy(msg.generation ?? null, false)
          return
        } else if (msg.type === 'output') {
          onOutputRef.current?.(msg)
        }
      }

      ws.onclose = (e) => {
        if (socketRef.current === ws) socketRef.current = null
        if (closed) return
        if (e.code === 4001) {
          // the room was restored (its 'version_restored' message may have been missed)
          dropLocalCopy(null, false)
          return
        }
        if (DENIED_CODES.includes(e.code)) {
          denied = true
          setStatus('denied')
          persistence?.clearData() // no access any more: do not keep a copy here
          persistence = null
          setUnsyncedEdits(slug, false)
          deleteRecoveredEdits(slug)
          return
        }
        if (!navigator.onLine) {
          setStatus('offline') // wait for the 'online' event instead of retrying
          return
        }
        setStatus(wasLive ? 'reconnecting' : 'connecting')
        retryTimer = setTimeout(connect, RETRY_MS)
      }
    }

    // ---- the room was restored: forget our copy and load the restored one.
    // Edits the server never got are kept as "recovered edits" for the user.
    let leaving = false
    const dropLocalCopy = async (generation, keepAsRecovered) => {
      if (leaving) return
      leaving = true
      closed = true // no more reconnects or sends from this copy
      clearTimeout(retryTimer)
      socketRef.current?.close()
      if (keepAsRecovered && !saveRecoveredEdits(slug, ydoc)) {
        // this browser cannot store them: hand them over as a download instead
        const language = ydoc.getMap('meta').get('language')
        try {
          downloadRecoveredZip(ydoc, FILE_NAMES[language] ?? 'main.txt', slug)
        } catch {
          // nothing more we can do
        }
      }
      setKnownGeneration(slug, generation)
      setUnsyncedEdits(slug, false)
      try {
        await persistence?.clearData()
      } catch {
        // nothing was stored
      }
      persistence = null
      window.location.reload()
    }

    // ---- going offline and back online
    const goOffline = () => {
      clearTimeout(retryTimer)
      setStatus('offline')
      // an open WebSocket is not always cut when the network goes (e.g. DevTools
      // "Offline"), so close it: from now on edits are only saved on this device
      socketRef.current?.close()
    }
    const goOnline = () => {
      clearTimeout(retryTimer)
      if (started && !socketRef.current) connect()
    }
    window.addEventListener('offline', goOffline)
    window.addEventListener('online', goOnline)

    // connect once the saved copy is loaded, so the server gets our offline edits
    // first (and does not seed starter code into a room we already have locally)
    const start = () => {
      if (started) return
      started = true
      connect()
    }
    const startTimer = setTimeout(start, LOCAL_LOAD_TIMEOUT_MS)
    if (persistence) persistence.whenSynced.then(start)
    else start()

    return () => {
      closed = true
      clearTimeout(startTimer)
      clearTimeout(retryTimer)
      window.removeEventListener('offline', goOffline)
      window.removeEventListener('online', goOnline)
      persistence?.destroy()
      awareness.destroy() // announces that our cursor is gone, while the socket is still open
      awareness.off('change', refreshStyles)
      styleEl.remove()
      if (awarenessRef.current === awareness) awarenessRef.current = null
      socketRef.current?.close()
      socketRef.current = null
    }
  }, [slug, ydoc, listeners])

  // send one JSON message to the server; does nothing while not connected
  const sendJson = useCallback((obj) => {
    const ws = socketRef.current
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(obj))
  }, [])

  const sendOutput = useCallback(
    (output, isError) => sendJson({ type: 'output', output, isError }),
    [sendJson],
  )

  // the server applies this to the shared doc and sends the result to everyone
  const sendLanguage = useCallback(
    (language, snippet) => sendJson({ type: 'language', language, snippet }),
    [sendJson],
  )

  return {
    ydoc,
    awarenessRef,
    status,
    presence,
    sendOutput,
    sendLanguage,
    sendJson,
    subscribe: listeners.subscribe,
  }
}