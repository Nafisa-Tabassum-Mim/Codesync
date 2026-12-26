import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertCircle,
  ArrowDown,
  Loader2,
  MessageSquare,
  RefreshCw,
  RotateCcw,
  Send,
  Wifi,
  WifiOff,
  X,
} from 'lucide-react'
import { getRoomMessages, sendRoomMessage } from '../services/chatService.js'
import {
  CHAT_COUNTER_THRESHOLD,
  MAX_CHAT_CHARS,
  avatarStyleFor,
  formatDateKey,
  formatDateLabel,
  formatMessageTime,
  getInitials,
  mergeServerMessages,
  reconcileMessage,
  shouldGroupWithPrevious,
} from './chatHelpers.js'

const NEAR_BOTTOM_PX = 96

function makeClientId() {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) return crypto.randomUUID()
  return `tmp-${Date.now()}-${Math.random().toString(36).slice(2, 9)}`
}

const STATUS_BADGE = {
  live: { label: 'Live', cls: 'border-emerald-400/30 bg-emerald-400/10 text-emerald-300', icon: Wifi },
  online: { label: 'Syncing', cls: 'border-sky-400/30 bg-sky-400/10 text-sky-300', icon: Loader2, spin: true },
  connecting: { label: 'Connecting · HTTP ready', cls: 'border-yellow-400/30 bg-yellow-400/10 text-yellow-200', icon: Loader2, spin: true },
  reconnecting: { label: 'Reconnecting · HTTP ready', cls: 'border-yellow-400/30 bg-yellow-400/10 text-yellow-200', icon: Loader2, spin: true },
  error: { label: 'HTTP fallback', cls: 'border-amber-400/30 bg-amber-400/10 text-amber-200', icon: WifiOff },
  offline: { label: 'Offline', cls: 'border-gray-500/40 bg-white/5 text-gray-400', icon: WifiOff },
}

const ChatPanel = ({ slug, open, onClose, live, currentUser, onUnreadChange }) => {
  const [messages, setMessages] = useState([])
  const [hasMore, setHasMore] = useState(false)
  const [loading, setLoading] = useState(true)
  const [loadingOlder, setLoadingOlder] = useState(false)
  const [sendingHttp, setSendingHttp] = useState(false)
  const [error, setError] = useState('')
  const [chatError, setChatError] = useState('')
  const [draft, setDraft] = useState('')
  const [unread, setUnread] = useState(0)
  const [showJumpDown, setShowJumpDown] = useState(false)

  const listRef = useRef(null)
  const inputRef = useRef(null)
  const openRef = useRef(open)
  const stickToBottomRef = useRef(true)
  const prevStatusRef = useRef(live?.status)
  const pendingTimersRef = useRef(new Map())
  const activeSlugRef = useRef(slug)
  const seenIdsRef = useRef(new Set())
  const initializedRef = useRef(false)

  const socketStatus = live?.status ?? 'connecting'
  const isLive = socketStatus === 'live'
  const isOffline = socketStatus === 'offline'
  const currentUserId = currentUser?.id ?? null
  const currentUserName = currentUser?.name ?? 'You'
  const badge = STATUS_BADGE[socketStatus] ?? STATUS_BADGE.connecting
  const BadgeIcon = badge.icon

  useEffect(() => {
    openRef.current = open
    if (open) {
      requestAnimationFrame(() => {
        setUnread(0)
        inputRef.current?.focus()
      })
    }
  }, [open])

  useEffect(() => {
    onUnreadChange?.(open ? 0 : unread)
  }, [open, unread, onUnreadChange])

  useEffect(() => {
    const timers = pendingTimersRef.current
    return () => {
      for (const timer of timers.values()) clearTimeout(timer)
      timers.clear()
    }
  }, [])

  const scrollToBottom = useCallback((behavior = 'auto') => {
    const el = listRef.current
    if (!el) return
    el.scrollTo({ top: el.scrollHeight, behavior })
    stickToBottomRef.current = true
    setShowJumpDown(false)
  }, [])

  const clearPendingTimer = useCallback((clientId) => {
    if (!clientId) return
    const timer = pendingTimersRef.current.get(clientId)
    if (timer) {
      clearTimeout(timer)
      pendingTimersRef.current.delete(clientId)
    }
  }, [])

  const loadLatest = useCallback(async ({ countNewAsUnread = false } = {}) => {
    if (!slug) return
    const requestedSlug = slug
    try {
      const data = await getRoomMessages(requestedSlug)
      if (activeSlugRef.current !== requestedSlug) return
      const incoming = data.items || []
      if (countNewAsUnread && initializedRef.current && !openRef.current) {
        let unseen = 0
        for (const m of incoming) {
          if (typeof m.id === 'number' && !seenIdsRef.current.has(m.id) && m.user_id !== currentUserId) {
            unseen += 1
          }
        }
        if (unseen > 0) setUnread((u) => u + unseen)
      }
      for (const m of incoming) {
        if (typeof m.id === 'number') seenIdsRef.current.add(m.id)
      }
      initializedRef.current = true
      setMessages((prev) => (prev.length === 0 ? incoming : mergeServerMessages(prev, incoming)))
      setHasMore((prevHasMore) => prevHasMore || Boolean(data.has_more))
      setError('')
    } catch (err) {
      if (activeSlugRef.current !== requestedSlug) return
      setError(err.message || 'Could not load messages')
    } finally {
      if (activeSlugRef.current === requestedSlug) setLoading(false)
    }
  }, [slug, currentUserId])

  // Reset state and load room messages when switching rooms
  useEffect(() => {
    activeSlugRef.current = slug
    seenIdsRef.current = new Set()
    initializedRef.current = false
    for (const timer of pendingTimersRef.current.values()) clearTimeout(timer)
    pendingTimersRef.current.clear()

    let cancelled = false
    Promise.resolve().then(() => {
      if (cancelled) return
      setLoading(true)
      setMessages([])
      setHasMore(false)
      setError('')
      setChatError('')
      setUnread(0)
      setShowJumpDown(false)
      stickToBottomRef.current = true
      return loadLatest({ countNewAsUnread: false })
    })
    return () => {
      cancelled = true
    }
  }, [slug, loadLatest])

  // Reload missed messages automatically after a WebSocket reconnect
  useEffect(() => {
    const prev = prevStatusRef.current
    prevStatusRef.current = socketStatus
    if (socketStatus === 'live' && prev && prev !== 'live') {
      loadLatest({ countNewAsUnread: true })
    }
  }, [socketStatus, loadLatest])

  // Subscribe to incoming WebSocket chat & chat_error messages
  useEffect(() => {
    if (!live?.subscribe) return undefined
    return live.subscribe((msg) => {
      if (msg.type === 'chat' && msg.message) {
        const incoming = msg.message
        const isNew = typeof incoming.id === 'number' && !seenIdsRef.current.has(incoming.id)
        if (typeof incoming.id === 'number') seenIdsRef.current.add(incoming.id)
        const matchedClientId = msg.clientId || null
        if (matchedClientId) clearPendingTimer(matchedClientId)
        setMessages((prev) => {
          const fallbackClientId =
            matchedClientId ||
            prev.find(
              (m) =>
                m.status === 'pending' &&
                m.user_id === incoming.user_id &&
                m.text === incoming.text,
            )?.clientId ||
            null
          if (fallbackClientId) clearPendingTimer(fallbackClientId)
          return reconcileMessage(prev, incoming, fallbackClientId)
        })
        setChatError('')
        if (isNew && !openRef.current && incoming.user_id !== currentUserId) {
          setUnread((u) => u + 1)
        }
      } else if (msg.type === 'chat_error') {
        const failedClientId = msg.clientId || null
        if (failedClientId) {
          clearPendingTimer(failedClientId)
          setMessages((prev) =>
            prev.map((m) =>
              m.clientId === failedClientId
                ? { ...m, status: 'failed', error: msg.error || 'Could not send message' }
                : m,
            ),
          )
        }
        setChatError(msg.error || 'Could not send message')
      }
    })
  }, [live, clearPendingTimer, currentUserId])

  // Auto-scroll when opening or when messages arrive while near the bottom
  useEffect(() => {
    if (!open) return
    if (stickToBottomRef.current) {
      scrollToBottom('auto')
    } else {
      setShowJumpDown(true)
    }
  }, [open, messages.length, scrollToBottom])

  useEffect(() => {
    if (!open) return undefined
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  // Auto-resize textarea height
  useEffect(() => {
    const el = inputRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 120)}px`
  }, [draft, open])

  const handleScroll = () => {
    const el = listRef.current
    if (!el) return
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight
    const nearBottom = distance <= NEAR_BOTTOM_PX
    stickToBottomRef.current = nearBottom
    if (nearBottom) setShowJumpDown(false)
  }

  const handleLoadOlder = async () => {
    const oldestServerMsg = messages.find((m) => typeof m.id === 'number')
    if (!oldestServerMsg || loadingOlder) return
    const el = listRef.current
    const prevHeight = el?.scrollHeight ?? 0
    const prevTop = el?.scrollTop ?? 0
    setLoadingOlder(true)
    try {
      const data = await getRoomMessages(slug, { before: oldestServerMsg.id })
      const older = data.items || []
      setMessages((prev) => mergeServerMessages(prev, older))
      setHasMore(Boolean(data.has_more))
      setError('')
      requestAnimationFrame(() => {
        if (listRef.current) {
          listRef.current.scrollTop = listRef.current.scrollHeight - prevHeight + prevTop
        }
      })
    } catch (err) {
      setError(err.message || 'Could not load older messages')
    } finally {
      setLoadingOlder(false)
    }
  }

  const sendViaHttp = useCallback(
    async (text, clientId) => {
      setSendingHttp(true)
      try {
        const saved = await sendRoomMessage(slug, text)
        if (typeof saved?.id === 'number') seenIdsRef.current.add(saved.id)
        clearPendingTimer(clientId)
        setMessages((prev) => reconcileMessage(prev, saved, clientId))
        setChatError('')
      } catch (err) {
        clearPendingTimer(clientId)
        const message = err.message || 'Could not send message'
        setMessages((prev) =>
          prev.map((m) => (m.clientId === clientId ? { ...m, status: 'failed', error: message } : m)),
        )
        setChatError(message)
      } finally {
        setSendingHttp(false)
      }
    },
    [slug, clearPendingTimer],
  )

  const dispatchMessage = useCallback(
    (trimmed, existingClientId = null) => {
      const clientId = existingClientId || makeClientId()
      const optimistic = {
        id: clientId,
        clientId,
        user_id: currentUserId,
        user_name: currentUserName,
        text: trimmed,
        created_at: new Date().toISOString(),
        status: 'pending',
        error: null,
      }

      setChatError('')
      stickToBottomRef.current = true
      setMessages((prev) => {
        if (existingClientId) {
          return prev.map((m) => (m.clientId === existingClientId ? optimistic : m))
        }
        return [...prev, optimistic]
      })

      const sentOverSocket =
        isLive && live?.sendJson ? live.sendJson({ type: 'chat', text: trimmed, clientId }) !== false : false

      if (sentOverSocket) {
        // Fallback timeout in case the socket drops right after send()
        clearPendingTimer(clientId)
        const timer = setTimeout(() => {
          pendingTimersRef.current.delete(clientId)
          setMessages((prev) => {
            const stillPending = prev.some((m) => m.clientId === clientId && m.status === 'pending')
            if (!stillPending) return prev
            return prev.map((m) =>
              m.clientId === clientId
                ? { ...m, status: 'failed', error: 'Delivery timed out. Tap retry to resend.' }
                : m,
            )
          })
        }, 6000)
        pendingTimersRef.current.set(clientId, timer)
      } else {
        sendViaHttp(trimmed, clientId)
      }
    },
    [currentUserId, currentUserName, isLive, live, clearPendingTimer, sendViaHttp],
  )

  const sendMessage = () => {
    if (isOffline) return
    const trimmed = draft.trim()
    if (!trimmed || trimmed.length > MAX_CHAT_CHARS) return
    setDraft('')
    dispatchMessage(trimmed)
    requestAnimationFrame(() => scrollToBottom('smooth'))
  }

  const retryFailed = (msg) => {
    if (isOffline || !msg.text) return
    dispatchMessage(msg.text, msg.clientId)
  }

  const dismissFailed = (clientId) => {
    clearPendingTimer(clientId)
    setMessages((prev) => prev.filter((m) => m.clientId !== clientId))
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendMessage()
    }
  }

  const renderedItems = useMemo(() => {
    const out = []
    let lastDayKey = null
    let prevMsg = null
    for (const msg of messages) {
      const dayKey = formatDateKey(msg.created_at)
      if (dayKey !== lastDayKey) {
        out.push({ kind: 'date', key: `date-${dayKey}`, label: formatDateLabel(msg.created_at) })
        lastDayKey = dayKey
        prevMsg = null
      }
      out.push({
        kind: 'msg',
        key: msg.clientId || msg.id,
        msg,
        grouped: shouldGroupWithPrevious(prevMsg, msg),
        isOwn: currentUserId != null && msg.user_id === currentUserId,
      })
      prevMsg = msg
    }
    return out
  }, [messages, currentUserId])

  return (
    <div
      className={open ? 'fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-[2px]' : 'hidden'}
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-label="Room chat"
        className="flex h-full w-full max-w-md flex-col border-l border-white/15 bg-[#0f1220] shadow-2xl"
      >
        {/* Header */}
        <header className="border-b border-white/10 px-5 py-4">
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0">
              <h2 className="flex items-center gap-2 text-base font-semibold text-white">
                <MessageSquare size={18} className="text-orange-300" /> Room Chat
              </h2>
              <div className="mt-1.5 flex items-center gap-2">
                <span
                  className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] font-medium ${badge.cls}`}
                  title={live?.error || undefined}
                >
                  <BadgeIcon size={11} className={badge.spin ? 'animate-spin' : ''} />
                  {badge.label}
                </span>
                {!isLive && !isOffline && live?.reconnect && (
                  <button
                    type="button"
                    onClick={live.reconnect}
                    className="inline-flex items-center gap-1 rounded-full border border-white/15 px-2 py-0.5 text-[11px] text-gray-300 hover:border-orange-400/50 hover:text-orange-200"
                  >
                    <RefreshCw size={10} /> Reconnect
                  </button>
                )}
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close chat"
              className="rounded-lg p-2 text-gray-400 hover:bg-white/10 hover:text-white"
            >
              <X size={18} />
            </button>
          </div>
        </header>

        {/* Message stream */}
        <div className="relative flex min-h-0 flex-1 flex-col">
          <div
            ref={listRef}
            onScroll={handleScroll}
            className="min-h-0 flex-1 overflow-y-auto px-4 py-4"
          >
            {hasMore && (
              <div className="mb-3 text-center">
                <button
                  type="button"
                  onClick={handleLoadOlder}
                  disabled={loadingOlder}
                  className="inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-white/[0.03] px-3 py-1 text-xs text-gray-300 hover:bg-white/10 disabled:opacity-50"
                >
                  {loadingOlder && <Loader2 size={12} className="animate-spin" />}
                  {loadingOlder ? 'Loading…' : 'Load older messages'}
                </button>
              </div>
            )}

            {error && (
              <div className="mb-3 flex items-start justify-between gap-2 rounded-xl border border-red-400/30 bg-red-500/10 px-3 py-2.5 text-xs text-red-200">
                <span className="flex items-start gap-2">
                  <AlertCircle size={14} className="mt-0.5 shrink-0" />
                  {error}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setLoading(true)
                    loadLatest()
                  }}
                  className="shrink-0 rounded border border-red-300/30 px-2 py-0.5 text-[11px] hover:bg-red-400/20"
                >
                  Retry
                </button>
              </div>
            )}

            {loading ? (
              <div className="flex h-full flex-col items-center justify-center gap-2 py-16 text-sm text-gray-400">
                <Loader2 size={20} className="animate-spin text-orange-300" />
                Loading messages…
              </div>
            ) : messages.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center gap-2 py-16 text-center">
                <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-orange-400/10 text-orange-300">
                  <MessageSquare size={22} />
                </span>
                <p className="text-sm font-medium text-gray-200">No messages yet</p>
                <p className="max-w-[220px] text-xs text-gray-400">
                  Share notes, links, or coordinate changes with everyone in this room.
                </p>
              </div>
            ) : (
              <div>
                {renderedItems.map((item) => {
                  if (item.kind === 'date') {
                    return (
                      <div key={item.key} className="my-4 flex items-center gap-3 first:mt-0">
                        <span className="h-px flex-1 bg-white/10" />
                        <span className="text-[11px] font-medium text-gray-500">{item.label}</span>
                        <span className="h-px flex-1 bg-white/10" />
                      </div>
                    )
                  }

                  const { msg, grouped, isOwn } = item
                  const isPending = msg.status === 'pending'
                  const isFailed = msg.status === 'failed'
                  const time = formatMessageTime(msg.created_at)

                  if (isOwn) {
                    return (
                      <div
                        key={item.key}
                        className={`flex flex-col items-end ${grouped ? 'mt-1' : 'mt-3'}`}
                      >
                        {!grouped && (
                          <span className="mb-1 px-1 text-[11px] text-gray-500">
                            You{time ? ` · ${time}` : ''}
                          </span>
                        )}
                        <div
                          className={`max-w-[82%] rounded-2xl rounded-br-md border px-3.5 py-2 text-sm leading-relaxed ${
                            isFailed
                              ? 'border-red-400/40 bg-red-500/10 text-red-100'
                              : isPending
                                ? 'border-orange-300/20 bg-orange-400/10 text-orange-50/80'
                                : 'border-orange-400/30 bg-orange-400/15 text-orange-50'
                          }`}
                          title={time || undefined}
                        >
                          <p className="whitespace-pre-wrap break-words">{msg.text}</p>
                        </div>
                        {isPending && (
                          <span className="mt-1 flex items-center gap-1 px-1 text-[10px] text-gray-500">
                            <Loader2 size={10} className="animate-spin" /> Sending…
                          </span>
                        )}
                        {isFailed && (
                          <div className="mt-1 flex items-center gap-2 px-1 text-[11px] text-red-300">
                            <span>{msg.error || 'Failed to send'}</span>
                            <button
                              type="button"
                              onClick={() => retryFailed(msg)}
                              className="inline-flex items-center gap-1 underline hover:text-red-200"
                            >
                              <RotateCcw size={10} /> Retry
                            </button>
                            <button
                              type="button"
                              onClick={() => dismissFailed(msg.clientId)}
                              className="text-gray-400 hover:text-white"
                            >
                              Dismiss
                            </button>
                          </div>
                        )}
                      </div>
                    )
                  }

                  return (
                    <div
                      key={item.key}
                      className={`flex items-start gap-2.5 ${grouped ? 'mt-1' : 'mt-3'}`}
                    >
                      {grouped ? (
                        <span className="w-7 shrink-0" aria-hidden="true" />
                      ) : (
                        <span
                          className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-[11px] font-bold ring-1 ${avatarStyleFor(
                            msg.user_id,
                            msg.user_name,
                          )}`}
                          title={msg.user_name}
                        >
                          {getInitials(msg.user_name)}
                        </span>
                      )}
                      <div className="min-w-0 flex-1">
                        {!grouped && (
                          <div className="mb-1 flex items-baseline gap-2 px-0.5 text-xs">
                            <span className="font-semibold text-gray-200">{msg.user_name}</span>
                            <span className="text-[11px] text-gray-500">{time}</span>
                          </div>
                        )}
                        <div
                          className="inline-block max-w-[90%] rounded-2xl rounded-tl-md border border-white/10 bg-white/[0.04] px-3.5 py-2 text-sm leading-relaxed text-gray-100"
                          title={time || undefined}
                        >
                          <p className="whitespace-pre-wrap break-words">{msg.text}</p>
                        </div>
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </div>

          {showJumpDown && (
            <button
              type="button"
              onClick={() => scrollToBottom('smooth')}
              className="absolute bottom-3 left-1/2 flex -translate-x-1/2 items-center gap-1.5 rounded-full border border-orange-400/40 bg-[#171b2e] px-3 py-1.5 text-xs font-medium text-orange-200 shadow-lg hover:bg-[#1e243d]"
            >
              <ArrowDown size={13} /> New messages
            </button>
          )}
        </div>

        {/* Composer */}
        <footer className="border-t border-white/10 bg-black/20 px-4 py-3">
          {chatError && (
            <div
              role="alert"
              className="mb-2 flex items-start justify-between gap-2 rounded-lg border border-amber-400/30 bg-amber-400/10 px-2.5 py-1.5 text-xs text-amber-200"
            >
              <span>{chatError}</span>
              <button
                type="button"
                onClick={() => setChatError('')}
                aria-label="Dismiss error"
                className="shrink-0 text-amber-300/80 hover:text-amber-100"
              >
                <X size={13} />
              </button>
            </div>
          )}

          {!isLive && !isOffline && (
            <p className="mb-2 text-[11px] text-gray-400">
              Live sync is {socketStatus === 'error' ? 'unavailable' : 'connecting'} — messages still send securely via HTTP.
            </p>
          )}

          <div className="flex items-end gap-2">
            <textarea
              ref={inputRef}
              rows={1}
              maxLength={MAX_CHAT_CHARS}
              disabled={isOffline}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={
                isOffline
                  ? 'You are offline…'
                  : 'Write a message… (Enter to send, Shift+Enter for newline)'
              }
              aria-label="Chat message"
              className="max-h-[120px] min-h-[40px] min-w-0 flex-1 resize-none rounded-xl border border-white/15 bg-black/35 px-3.5 py-2.5 text-sm text-white placeholder-gray-500 outline-none focus:border-orange-400 disabled:cursor-not-allowed disabled:opacity-50"
            />
            <button
              type="button"
              disabled={isOffline || sendingHttp || !draft.trim()}
              onClick={sendMessage}
              aria-label="Send message"
              className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-orange-400 text-[#1a1208] transition hover:bg-orange-300 disabled:cursor-not-allowed disabled:opacity-40"
            >
              {sendingHttp ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} />}
            </button>
          </div>
          {draft.length >= CHAT_COUNTER_THRESHOLD && (
            <p
              className={`mt-1 text-right text-[11px] ${
                draft.length >= MAX_CHAT_CHARS ? 'text-red-400' : 'text-amber-300'
              }`}
            >
              {draft.length}/{MAX_CHAT_CHARS}
            </p>
          )}
        </footer>
      </section>
    </div>
  )
}

export default ChatPanel
