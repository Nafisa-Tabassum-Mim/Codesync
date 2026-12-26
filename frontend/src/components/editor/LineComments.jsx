import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { MessageCircle, X } from 'lucide-react'
import { createLineAnchor, getCommentLine } from './commentAnchors.js'
import './LineComments.css'

const MAX_TEXT = 1000

async function requestComments(url, options) {
  const response = await fetch(url, { credentials: 'same-origin', ...options })
  if (response.ok) return response.status === 204 ? null : response.json()
  let message = `Request failed (${response.status})`
  const data = await response.json().catch(() => null)
  if (typeof data?.detail === 'string') message = data.detail
  throw new Error(message)
}

export default function LineComments({ roomSlug, fileId, ydoc, ytext, editorHandle, subscribe, online, isOwner }) {
  const [threads, setThreads] = useState([])
  const [open, setOpen] = useState(false)
  const [draftLine, setDraftLine] = useState(null)
  const [draft, setDraft] = useState('')
  const [replies, setReplies] = useState({})
  const [selectedId, setSelectedId] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)
  const [userId, setUserId] = useState(null)
  const contextLine = useRef(null)
  const { editor, monaco } = editorHandle ?? {}
  const base = `/api/rooms/${encodeURIComponent(roomSlug)}/comments`
  const canPost = online && !busy

  const load = useCallback(async () => {
    if (!roomSlug || !fileId || !online) return
    try {
      const items = await requestComments(`${base}?file_id=${encodeURIComponent(fileId)}`)
      setThreads(items)
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [roomSlug, fileId, online, base])

  useEffect(() => {
    const task = setTimeout(() => { void load() }, 0)
    return () => clearTimeout(task)
  }, [load])
  useEffect(() => {
    if (!subscribe) return
    const offComments = subscribe('comments_changed', load)
    const offInit = subscribe('init', (message) => setUserId(message.you?.id ?? null))
    return () => { offComments(); offInit() }
  }, [subscribe, load])

  useEffect(() => {
    if (!ytext) return
    const refresh = () => setRevision((value) => value + 1)
    ytext.observe(refresh)
    return () => ytext.unobserve(refresh)
  }, [ytext])

  const roots = useMemo(() => threads.filter((item) => item.reply_to == null), [threads])
  const locations = useMemo(() => {
    const result = new Map()
    for (const item of roots) result.set(item.id, getCommentLine(ydoc, ytext, item))
    return result
  }, [roots, ydoc, ytext, revision])

  const startComment = useCallback((lineNumber) => {
    if (!online) { setError('Reconnecting...'); setOpen(true); return }
    if (!Number.isInteger(lineNumber) || lineNumber < 1) return
    setDraftLine(lineNumber)
    setDraft('')
    setError('')
    setOpen(true)
  }, [online])

  useEffect(() => {
    if (!editor || !monaco || !ytext) return
    editor.updateOptions({ glyphMargin: true })
    const decorations = editor.createDecorationsCollection()
    const draw = () => {
      const marks = roots.flatMap((item) => {
        const position = locations.get(item.id)
        if (!position?.line) return []
        return [{
          range: new monaco.Range(position.line, 1, position.line, 1),
          options: {
            glyphMarginClassName: 'codesync-comment-glyph',
            glyphMarginHoverMessage: { value: item.resolved ? 'Resolved comment' : 'Open comment' },
          },
        }]
      })
      decorations.set(marks)
    }
    draw()
    const mouse = editor.onMouseDown((event) => {
      if (event.event.rightButton) {
        contextLine.current = event.target.position?.lineNumber ?? editor.getPosition()?.lineNumber
      }
      if (event.target.type !== monaco.editor.MouseTargetType.GUTTER_GLYPH_MARGIN) return
      const line = event.target.position?.lineNumber
      const match = roots.find((item) => locations.get(item.id)?.line === line)
      if (match) {
        setSelectedId(match.id)
        setDraftLine(null)
        setOpen(true)
      }
    })
    const action = editor.addAction({
      id: 'codesync-add-line-comment',
      label: 'Add comment',
      contextMenuGroupId: 'navigation',
      contextMenuOrder: 2,
      run: () => startComment(contextLine.current ?? editor.getPosition()?.lineNumber),
    })
    return () => {
      action?.dispose()
      mouse.dispose()
      decorations.clear()
      editor.updateOptions({ glyphMargin: false })
    }
  }, [editor, monaco, ytext, roots, locations, startComment])

  async function submit(action) {
    if (!canPost) return
    setBusy(true)
    setError('')
    try {
      await action()
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  function postThread(event) {
    event.preventDefault()
    const model = editor?.getModel()
    if (!model || !ytext || !draft.trim() || !draftLine) return
    if (draftLine > model.getLineCount()) { setError('Line removed'); return }
    const text = model.getLineContent(draftLine)
    if (text.length > MAX_TEXT) { setError('Line text is too long'); return }
    const anchor = createLineAnchor(ydoc, ytext, model.getOffsetAt({ lineNumber: draftLine, column: 1 }))
    submit(async () => {
      const created = await requestComments(base, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ file_id: fileId, line: draftLine, anchor, line_text: text, text: draft.trim() }),
      })
      setDraft('')
      setDraftLine(null)
      setSelectedId(created.id)
    })
  }

  function postReply(event, rootId) {
    event.preventDefault()
    const text = (replies[rootId] ?? '').trim()
    if (!text) return
    submit(async () => {
      await requestComments(`${base}/${rootId}/replies`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text }),
      })
      setReplies((value) => ({ ...value, [rootId]: '' }))
    })
  }

  function resolveComment(item) {
    submit(() => requestComments(`${base}/${item.id}/resolved`, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ resolved: !item.resolved }),
    }))
  }

  function deleteComment(item) {
    if (!window.confirm('Delete this comment?')) return
    submit(() => requestComments(`${base}/${item.id}`, { method: 'DELETE' }))
  }

  return (
    <>
      <button type="button" onClick={() => setOpen((value) => !value)}
        className="absolute right-3 top-3 z-20 flex items-center gap-2 rounded-md border border-orange-400/30 bg-[#161824] px-3 py-1.5 text-xs text-orange-200 hover:border-orange-400">
        <MessageCircle size={15} /> Comments ({roots.length})
      </button>
      {open && (
        <aside aria-label="Line comments" className="absolute bottom-2 right-2 top-12 z-20 flex w-[min(360px,95%)] flex-col overflow-hidden rounded-lg border border-white/15 bg-[#10121e] text-sm text-white shadow-2xl">
          <div className="flex items-center justify-between border-b border-white/10 px-3 py-2">
            <strong>Comments</strong>
            <button type="button" aria-label="Close comments" onClick={() => setOpen(false)}><X size={18} /></button>
          </div>
          {!online && <p className="bg-amber-500/10 p-2 text-xs text-amber-200">Reconnecting... Posting is disabled.</p>}
          {error && <p role="alert" className="bg-red-500/10 p-2 text-xs text-red-300">{error}</p>}
          <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3">
            {draftLine !== null && (
              <form onSubmit={postThread} className="space-y-2 rounded-lg border border-orange-400/30 p-3">
                <strong>Comment on line {draftLine}</strong>
                <textarea aria-label="New line comment" value={draft} maxLength={MAX_TEXT} rows={3}
                  onChange={(event) => setDraft(event.target.value)}
                  className="w-full rounded bg-white/10 p-2 outline-none" placeholder="Write a comment..." />
                <div className="flex items-center justify-between gap-2 text-xs text-gray-400">
                  <span>{draft.length}/{MAX_TEXT}</span>
                  <button disabled={!canPost || !draft.trim()} className="rounded bg-orange-400 px-3 py-1.5 font-semibold text-black disabled:opacity-40">Post</button>
                </div>
              </form>
            )}
            {roots.length === 0 && <p className="text-gray-400">No comments on this file yet. Right-click a code line to add one.</p>}
            {roots.map((item) => {
              const position = locations.get(item.id)
              const allowed = isOwner || (userId != null && Number(userId) === Number(item.author_id))
              const threadReplies = threads.filter((reply) => reply.reply_to === item.id)
              return (
                <div key={item.id} className={`space-y-2 rounded-lg border p-3 ${item.id === selectedId ? 'border-orange-400/70' : 'border-white/10'}`}>
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-gray-400">
                    <span>{position?.line ? `Line ${position.line}` : 'Line removed'}</span>
                    <span>{item.resolved ? 'Resolved' : 'Open'}</span>
                  </div>
                  {position?.state === 'changed' && <p className="text-xs text-amber-300">Code changed</p>}
                  {position?.state === 'removed' && <p className="text-xs text-amber-300">Line removed</p>}
                  <p className="font-medium text-orange-200">{item.author_name}</p>
                  <p className="whitespace-pre-wrap break-words">{item.text}</p>
                  {threadReplies.map((reply) => (
                    <div key={reply.id} className="ml-3 rounded border-l border-white/20 pl-3">
                      <p className="text-xs text-orange-200">{reply.author_name}</p>
                      <p className="whitespace-pre-wrap break-words">{reply.text}</p>
                      {(isOwner || (userId != null && Number(userId) === Number(reply.author_id))) && (
                        <button type="button" disabled={!canPost} onClick={() => deleteComment(reply)} className="mt-1 text-xs text-red-300 disabled:opacity-50">Delete reply</button>
                      )}
                    </div>
                  ))}
                  {allowed && (
                    <div className="flex gap-3 text-xs">
                      <button type="button" disabled={!canPost} onClick={() => resolveComment(item)} className="text-orange-300 disabled:opacity-50">
                        {item.resolved ? 'Reopen' : 'Resolve'}
                      </button>
                      <button type="button" disabled={!canPost} onClick={() => deleteComment(item)} className="text-red-300 disabled:opacity-50">Delete</button>
                    </div>
                  )}
                  <form onSubmit={(event) => postReply(event, item.id)} className="flex gap-2">
                    <input aria-label={`Reply to ${item.author_name}`} value={replies[item.id] ?? ''} maxLength={MAX_TEXT}
                      onChange={(event) => setReplies((value) => ({ ...value, [item.id]: event.target.value }))}
                      className="min-w-0 flex-1 rounded bg-white/10 px-2 py-1.5 text-xs outline-none" placeholder="Reply..." />
                    <button disabled={!canPost || !(replies[item.id] ?? '').trim() || threadReplies.length >= 50}
                      className="rounded bg-orange-400 px-2 py-1 text-xs font-semibold text-black disabled:opacity-40">Reply</button>
                  </form>
                </div>
              )
            })}
          </div>
        </aside>
      )}
    </>
  )
}
