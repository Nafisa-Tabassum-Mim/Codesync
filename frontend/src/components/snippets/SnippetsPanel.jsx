import { useCallback, useEffect, useState } from 'react'
import { BookmarkPlus, Check, Code2, Copy, Search, Trash2, X } from 'lucide-react'
import { toast } from 'react-toastify'
import { createSnippet, deleteSnippet, listSnippets } from '../services/snippetService'
import { copyText } from '../services/roomService'

const SnippetsPanel = ({ editor, fallbackLanguage = 'plaintext', isViewer = false, onClose }) => {
  const [snippets, setSnippets] = useState(null)
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [langFilter, setLangFilter] = useState('')
  const [title, setTitle] = useState('')
  const [saving, setSaving] = useState(false)
  const [saveNotice, setSaveNotice] = useState('')
  const [copiedId, setCopiedId] = useState(null)

  const load = useCallback(async (q, lang) => {
    try {
      const items = await listSnippets({ q, language: lang })
      setSnippets(items)
      setError('')
    } catch (err) {
      setError(err.message || 'Could not load snippets')
    }
  }, [])

  useEffect(() => {
    const timer = setTimeout(() => {
      load(query, langFilter)
    }, 150)
    return () => clearTimeout(timer)
  }, [query, langFilter, load])

  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  const handleSaveSelected = async (e) => {
    e.preventDefault()
    setSaveNotice('')
    const model = editor?.getModel?.()
    const selection = editor?.getSelection?.()
    const selectedCode =
      model && selection && !selection.isEmpty() ? model.getValueInRange(selection) : ''

    if (!selectedCode) {
      setSaveNotice('Select some code in the editor first.')
      return
    }

    const language = model.getLanguageId?.() || fallbackLanguage || 'plaintext'
    setSaving(true)
    try {
      const created = await createSnippet({
        title: title.trim() || 'Untitled',
        language,
        code: selectedCode,
      })
      setTitle('')
      setSnippets((prev) => (prev ? [created, ...prev] : [created]))
      toast.success(`Saved "${created.title}"`)
    } catch (err) {
      setSaveNotice(err.message || 'Could not save snippet')
    } finally {
      setSaving(false)
    }
  }

  const handleInsert = (snippet) => {
    if (isViewer || !editor) return
    const selection = editor.getSelection() || {
      startLineNumber: 1,
      startColumn: 1,
      endLineNumber: 1,
      endColumn: 1,
    }
    editor.pushUndoStop()
    editor.executeEdits('snippet', [
      {
        range: selection,
        text: snippet.code,
        forceMoveMarkers: true,
      },
    ])
    editor.pushUndoStop()
    editor.focus()
    toast.success(`Inserted "${snippet.title}"`)
  }

  const handleCopy = async (snippet) => {
    if (await copyText(snippet.code)) {
      setCopiedId(snippet.id)
      setTimeout(() => setCopiedId((cur) => (cur === snippet.id ? null : cur)), 1500)
    } else {
      toast.error('Could not copy snippet')
    }
  }

  const handleDelete = async (snippet) => {
    try {
      await deleteSnippet(snippet.id)
      setSnippets((prev) => (prev ? prev.filter((item) => item.id !== snippet.id) : prev))
    } catch (err) {
      toast.error(err.message || 'Could not delete snippet')
    }
  }

  const languages = Array.from(new Set((snippets || []).map((s) => s.language))).sort()

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/60"
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-label="Snippet library"
        className="flex h-full w-full max-w-sm flex-col border-l border-white/15 bg-[#10121e] p-5 shadow-2xl"
      >
        <div className="flex items-center justify-between">
          <h2 className="flex items-center gap-2 text-lg font-semibold">
            <Code2 size={18} className="text-orange-300" /> Snippets
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close snippets"
            className="rounded p-2 hover:bg-white/10"
          >
            <X size={18} />
          </button>
        </div>
        <p className="mt-1 text-sm text-gray-400">
          Your private reusable snippets across all rooms.
        </p>

        <form
          onSubmit={handleSaveSelected}
          className="mt-4 space-y-2 rounded-xl border border-white/10 bg-white/[0.03] p-3"
        >
          <input
            type="text"
            maxLength={80}
            value={title}
            onChange={(e) => {
              setTitle(e.target.value)
              if (saveNotice) setSaveNotice('')
            }}
            placeholder="Snippet title (optional)"
            aria-label="Snippet title"
            className="w-full rounded-lg border border-white/10 bg-black/30 px-3 py-1.5 text-sm text-white placeholder-gray-500 outline-none focus:border-orange-400"
          />
          <button
            type="submit"
            disabled={saving}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-orange-400 px-3 py-2 text-sm font-semibold text-[#1a1208] hover:bg-orange-300 disabled:opacity-60"
          >
            <BookmarkPlus size={15} />
            {saving ? 'Saving...' : 'Save selected code'}
          </button>
          {saveNotice && (
            <p role="alert" className="text-xs text-amber-300">
              {saveNotice}
            </p>
          )}
        </form>

        <div className="mt-4 flex gap-2">
          <div className="relative flex-1">
            <Search size={14} className="pointer-events-none absolute left-3 top-2.5 text-gray-500" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search snippets..."
              aria-label="Search snippets"
              className="w-full rounded-lg border border-white/10 bg-white/5 py-1.5 pl-8 pr-3 text-sm text-white placeholder-gray-500 outline-none focus:border-orange-400"
            />
          </div>
          <select
            value={langFilter}
            onChange={(e) => setLangFilter(e.target.value)}
            aria-label="Filter by language"
            className="rounded-lg border border-white/10 bg-white/5 px-2.5 py-1.5 text-xs text-gray-200 outline-none focus:border-orange-400 [&>option]:bg-[#10121e]"
          >
            <option value="">All</option>
            {languages.map((lang) => (
              <option key={lang} value={lang}>
                {lang}
              </option>
            ))}
          </select>
        </div>

        <div className="mt-4 min-h-0 flex-1 space-y-2.5 overflow-y-auto pr-1">
          {error && (
            <p className="rounded-lg border border-red-400/30 bg-red-500/10 px-4 py-3 text-sm text-red-200">
              {error}
            </p>
          )}
          {snippets === null ? (
            <p className="py-10 text-center text-sm text-gray-400">Loading snippets…</p>
          ) : snippets.length === 0 ? (
            <p className="py-10 text-center text-sm text-gray-400">
              {query || langFilter
                ? 'No matching snippets.'
                : 'No snippets yet. Select code in the editor to save one.'}
            </p>
          ) : (
            snippets.map((s) => (
              <div
                key={s.id}
                className="rounded-xl border border-white/10 bg-white/[0.03] p-3"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h3 className="truncate text-sm font-medium text-white">{s.title}</h3>
                    <span className="mt-0.5 inline-block rounded bg-white/10 px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-gray-300">
                      {s.language}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleDelete(s)}
                    aria-label={`Delete ${s.title}`}
                    title="Delete snippet"
                    className="rounded p-1 text-gray-400 hover:bg-red-500/15 hover:text-red-300"
                  >
                    <Trash2 size={14} />
                  </button>
                </div>

                <pre className="mt-2 max-h-20 overflow-hidden rounded-lg bg-black/40 p-2 font-mono text-[11px] leading-snug text-gray-300">
                  {s.code}
                </pre>

                <div className="mt-2.5 flex items-center gap-2">
                  <button
                    type="button"
                    disabled={isViewer}
                    onClick={() => handleInsert(s)}
                    title={isViewer ? 'Viewers cannot edit code' : 'Insert at cursor'}
                    className="flex-1 rounded-lg bg-orange-400/90 px-2.5 py-1.5 text-xs font-semibold text-[#1a1208] hover:bg-orange-300 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    Insert
                  </button>
                  <button
                    type="button"
                    onClick={() => handleCopy(s)}
                    className="inline-flex items-center gap-1 rounded-lg border border-white/15 px-2.5 py-1.5 text-xs text-gray-200 hover:bg-white/10"
                  >
                    {copiedId === s.id ? <Check size={13} className="text-emerald-300" /> : <Copy size={13} />}
                    {copiedId === s.id ? 'Copied' : 'Copy'}
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      </section>
    </div>
  )
}

export default SnippetsPanel
