import './monacoSetup.js' // must run before <Editor/> mounts
import Editor from '@monaco-editor/react'
import { Check, Copy, Download, FileCode2 } from 'lucide-react'
import { toast } from 'react-toastify'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { MonacoBinding } from 'y-monaco'
import { UndoManager } from 'yjs'
import { CODE_SNIPPETS, FILE_NAMES } from './constants.js'
import LanguageSelector from './LanguageSelector.jsx'
import FileExplorer from './FileExplorer.jsx'
import { getFileLanguage, getWorkspaceFile, getWorkspaceFileText, getWorkspaceFiles } from './workspaceFiles.js'
import Output from './Output.jsx'
import RecoveredEdits from './RecoveredEdits.jsx'
import { MAX_CODE_CHARS, SIZE_WARNING_CHARS, countChars } from './runLimits.js'
import { downloadTextFile, fixContextMenuPaste, isSaveShortcut } from './editorShortcuts.js'
import { copyText } from '../services/roomService.js'
import { useRoomSocket } from './useRoomSocket.js'
import LineComments from './LineComments.jsx'

// custom dark theme: navy background, light-orange and blue syntax colors
const defineThemes = (monaco) => {
  monaco.editor.defineTheme('codesync-dark', {
    base: 'vs-dark',
    inherit: true,
    rules: [
      { token: 'keyword', foreground: 'fdba74' },
      { token: 'string', foreground: '7dd3fc' },
      { token: 'number', foreground: 'fcd34d' },
      { token: 'type', foreground: '93c5fd' },
      { token: 'comment', foreground: '64748b', fontStyle: 'italic' },
    ],
    colors: {
      'editor.background': '#0a0c16',
      'editor.lineHighlightBackground': '#ffffff0a',
      'editorLineNumber.foreground': '#475569',
      'editorLineNumber.activeForeground': '#fdba74',
      'editorCursor.foreground': '#fdba74',
      'editor.selectionBackground': '#fb923c33',
    },
  })
}

// Monaco's built-in JS/TS checker can leave stale error marks on a model after
// its language changes (a late result arrives). Remove marks from checkers that
// don't match the model's current language.
function clearStaleMarkers(monaco, model) {
  const lang = model.getLanguageId()
  for (const owner of ['javascript', 'typescript']) {
    if (owner !== lang && monaco.editor.getModelMarkers({ resource: model.uri, owner }).length) {
      monaco.editor.setModelMarkers(model, owner, [])
    }
  }
}

const CodeEditor = ({
  initialLanguage = 'javascript',
  roomSlug,
  theme = 'codesync-dark',
  fontSize = 14,
  role: initialRole = 'editor',
  onLive,
  onEditorReady,
  onVoiceSocket,
  isOwner = false,
}) => {
  const editorRef = useRef(null)
  const monacoRef = useRef(null)
  const bindingRef = useRef(null)
  const undoRef = useRef(null)
  const markerListener = useRef(null)
  const cursorListener = useRef(null)
  const sizeListener = useRef(null)
  const pasteFix = useRef(null) // Feature 13d: right-click Paste
  const runRef = useRef(null) // Feature 13d: Output's Run, for Ctrl+Enter
  const downloadRef = useRef(null) // Feature 13d: download the open file, for Ctrl+S

  const [language, setLanguage] = useState(initialLanguage)
  const [selectedFileId, setSelectedFileId] = useState(null)
  const [, setFileRevision] = useState(0)
  const [result, setResult] = useState(null)
  const [cursor, setCursor] = useState({ line: 1, col: 1 })
  const [commentEditor, setCommentEditor] = useState(null)
  const [codeChars, setCodeChars] = useState(0)
  const [copied, setCopied] = useState(false)

  const onOutput = useCallback((msg) => {
    setResult({ text: msg.output, isError: msg.isError, by: msg.user })
  }, [])

  const seed = useMemo(
    () => ({ language: initialLanguage, snippet: CODE_SNIPPETS[initialLanguage] ?? '' }),
    [initialLanguage],
  )

  const {
    ydoc,
    awarenessRef,
    status,
    error: socketError,
    presence,
    role: socketRole,
    reconnect,
    sendOutput,
    sendLanguage,
    sendJson,
    subscribe,
    sendRoomEvent,
    subscribeRoomEvent,
  } = useRoomSocket(roomSlug, { onOutput, seed })
  const effectiveRole = socketRole ?? initialRole
  const isViewer = effectiveRole === 'viewer'
  const selectedFile = getWorkspaceFile(ydoc, selectedFileId)
  const activeFileId = selectedFile ? selectedFileId : null
  const selectedText = activeFileId
    ? getWorkspaceFileText(ydoc, activeFileId)
    : ydoc.getText('text')

  useEffect(() => {
    const workspace = getWorkspaceFiles(ydoc)
    const refreshFiles = (events) => {
      if (events && !events.some((event) => event.path.length <= 1)) return
      setFileRevision((value) => value + 1)
      setSelectedFileId((id) => (id && !workspace.has(id) ? null : id))
    }
    workspace.observeDeep(refreshFiles)
    return () => workspace.unobserveDeep(refreshFiles)
  }, [ydoc])

  useEffect(() => {
    awarenessRef.current?.setLocalStateField('fileId', activeFileId)
  }, [activeFileId, awarenessRef, status])

  const handleSelectFile = (id) => {
    setCommentEditor(null)
    setSelectedFileId(id)
    setResult(null)
  }


  // the shared language lives inside the Yjs doc, so every client switches together
  useEffect(() => {
    const meta = ydoc.getMap('meta')
    const sync = () => setLanguage(meta.get('language') ?? initialLanguage)

    sync()
    meta.observe(sync)

    return () => meta.unobserve(sync)
  }, [ydoc, initialLanguage])


  // tear down the undo manager, the Yjs binding and the marker listener with the component
  useEffect(
    () => () => {
      undoRef.current?.destroy()
      bindingRef.current?.destroy()
      markerListener.current?.dispose()
      cursorListener.current?.dispose()
      sizeListener.current?.dispose()
      pasteFix.current?.dispose()
      onEditorReady?.(null)
    },
    [onEditorReady],
  )

  // tell the page who is connected (the header shows it), and hand it the
  // shared socket so room features (chat, voice) can send and listen
  useEffect(() => {
    onLive?.({ status, error: socketError, presence, role: effectiveRole, reconnect, sendJson, subscribe })
  }, [status, socketError, presence, effectiveRole, reconnect, sendJson, subscribe, onLive])

  useEffect(() => {
    onVoiceSocket?.({ sendRoomEvent, subscribeRoomEvent })
    return () => onVoiceSocket?.(null)
  }, [onVoiceSocket, sendRoomEvent, subscribeRoomEvent])

  const handleResult = (r) => {
    setResult({ ...r, by: null })
    // others in the room see a limit message (e.g. memory limit) as the last output line
    const shared = r.message ? [r.text.trimEnd(), `[${r.message}]`].filter(Boolean).join('\n') : r.text
    sendOutput(shared, r.isError)
  }

  const onMount = (editor, monaco) => {
    bindingRef.current?.destroy()
    undoRef.current?.destroy()
    markerListener.current?.dispose()
    cursorListener.current?.dispose()
    sizeListener.current?.dispose()
    pasteFix.current?.dispose()
    monacoRef.current = monaco
    editorRef.current = editor
    onEditorReady?.(editor)
    setCommentEditor({ editor, monaco })
    const model = editor.getModel()
    monaco.editor.setModelLanguage(model, editorLanguage)

    // whenever Monaco updates marks, drop stale ones from the other language's checker
    markerListener.current = monaco.editor.onDidChangeMarkers(() => {
      const m = editor.getModel()
      if (m) clearStaleMarkers(monaco, m)
    })

    model.setEOL(monaco.editor.EndOfLineSequence.LF) // Yjs text uses \n; Windows must not add \r\n

    // Yjs <-> Monaco. Passing the awareness object is what shows other people's
    // cursors and selections (the name labels are styled in useRoomSocket).
    bindingRef.current = new MonacoBinding(
      selectedText ?? ydoc.getText('text'),
      model,
      new Set([editor]),
      awarenessRef.current,
    )

    // Per-user undo/redo. y-monaco tags this user's edits with the binding itself,
    // so tracking only the binding means Ctrl+Z never undoes other people's typing
    // or changes made by the server (like a language switch).
    undoRef.current?.destroy()
    const undoManager = new UndoManager(selectedText ?? ydoc.getText('text'), {
      trackedOrigins: new Set([bindingRef.current]),
    })
    undoRef.current = undoManager
    // replace Monaco's own undo (which knows nothing about other users' edits)
    const { KeyMod, KeyCode } = monaco
    editor.addCommand(KeyMod.CtrlCmd | KeyCode.KeyZ, () => undoManager.undo())
    editor.addCommand(KeyMod.CtrlCmd | KeyMod.Shift | KeyCode.KeyZ, () => undoManager.redo())
    editor.addCommand(KeyMod.CtrlCmd | KeyCode.KeyY, () => undoManager.redo())
    // Feature 13d: Ctrl+Enter runs the code (same rules as the Run button)
    editor.addCommand(KeyMod.CtrlCmd | KeyCode.Enter, () => runRef.current?.())
    pasteFix.current = fixContextMenuPaste(monaco, editor, () =>
      toast.info('Your browser blocked pasting from the menu. Use Ctrl+V instead.', { toastId: 'paste-blocked' }),
    )

    cursorListener.current = editor.onDidChangeCursorPosition((e) =>
      setCursor({ line: e.position.lineNumber, col: e.position.column }),
    )
    // Feature 13a: count characters the way the server does, for the size counter
    const updateSize = () => setCodeChars(countChars(model.getValue()))
    updateSize()
    sizeListener.current = editor.onDidChangeModelContent(updateSize)
    editor.focus()
  }

  // Switch the shared language and load that language's starter snippet.
  // The server applies both changes as one Yjs transaction for every client.
  const onSelect = (lang) => sendLanguage(lang, CODE_SNIPPETS[lang] ?? '')

  const denied = status === 'denied'
  const options = useMemo(
    () => ({
      fontSize,
      readOnly: denied || isViewer,
      minimap: { enabled: false },
      padding: { top: 24 }, // room above line 1 for other people's name labels
      scrollBeyondLastLine: false,
      automaticLayout: true,
      tabSize: 4,
      insertSpaces: true,
      detectIndentation: false,
    }),
    [fontSize, denied, isViewer],
  )

  const mainFileName = FILE_NAMES[language] ?? 'main.txt'
  const fileName = selectedFile?.get('name') ?? mainFileName

  // Feature 13d: download or copy the open file
  const downloadFile = () => downloadTextFile(fileName, editorRef.current?.getValue() ?? '')
  const copyCode = async () => {
    if (await copyText(editorRef.current?.getValue() ?? '')) {
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } else {
      toast.error('Could not copy. Select the code and press Ctrl+C instead.', { toastId: 'copy-error' })
    }
  }
  useEffect(() => {
    downloadRef.current = downloadFile
  })

  // Ctrl+S anywhere in the room downloads the open file instead of saving the page
  useEffect(() => {
    const onKeyDown = (e) => {
      if (!isSaveShortcut(e)) return
      e.preventDefault()
      downloadRef.current?.()
    }
    window.addEventListener('keydown', onKeyDown, true)
    return () => window.removeEventListener('keydown', onKeyDown, true)
  }, [])
  const editorLanguage = selectedFile ? getFileLanguage(fileName) : language
  // Apply the selected file's language to Monaco and clear stale error marks.
  useEffect(() => {
    const monaco = monacoRef.current
    const model = editorRef.current?.getModel()
    if (!monaco || !model) return
    monaco.editor.setModelLanguage(model, editorLanguage)
    clearStaleMarkers(monaco, model)
  }, [editorLanguage])
  return (
    <div className="relative z-10 grid min-h-0 flex-1 gap-4 p-4 pt-0 sm:px-6 lg:grid-cols-[14rem_minmax(0,1fr)_380px] lg:grid-rows-[minmax(0,1fr)]">
      {/* editor card */}
      <FileExplorer
        ydoc={ydoc}
        selectedFileId={activeFileId}
        mainFileName={mainFileName}
        onSelectFile={handleSelectFile}
        canExport={status === 'live'}
        roomSlug={roomSlug}
        isViewer={isViewer}
      />
      <section className="flex h-[65vh] min-h-0 flex-col overflow-hidden rounded-xl border border-white/10 bg-[#0a0c16] lg:h-auto">
        {/* tab bar */}
        <div className="flex border-b border-white/10 bg-white/[0.02]">
          <div className="flex items-center gap-2 border-b-2 border-orange-400 bg-orange-400/10 px-4 py-2.5 text-sm text-white">
            <FileCode2 size={15} className="text-orange-300" />
            {fileName}
          </div>
          {/* Feature 13d: copy or download the open file */}
          <div className="ml-auto flex items-center gap-1 px-2">
            <button
              type="button"
              onClick={copyCode}
              title={`Copy the code in ${fileName}`}
              className="flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs text-gray-300 hover:bg-white/10 hover:text-white"
            >
              {copied ? <Check size={14} className="text-emerald-300" /> : <Copy size={14} />}
              {copied ? 'Copied' : 'Copy code'}
            </button>
            <button
              type="button"
              onClick={downloadFile}
              title={`Download ${fileName} (Ctrl+S)`}
              className="flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs text-gray-300 hover:bg-white/10 hover:text-white"
            >
              <Download size={14} />
              Download {fileName}
            </button>
          </div>
        </div>

        {/* Feature 9: offline edits kept because the room was restored meanwhile */}
        <RecoveredEdits
          slug={roomSlug}
          ydoc={ydoc}
          mainFileName={mainFileName}
          isLive={status === 'live'}
          isViewer={isViewer}
        />

        <div className="relative min-h-0 flex-1">
          <Editor
            key={activeFileId ?? 'main'}
            height="100%"
            language={editorLanguage}
            theme={theme}
            beforeMount={defineThemes}
            onMount={onMount}
            options={options}
          />
          <LineComments roomSlug={roomSlug} fileId={activeFileId ?? 'main'} ydoc={ydoc}
            ytext={selectedText} editorHandle={commentEditor} subscribe={subscribeRoomEvent}
            online={status === 'live'} isOwner={isOwner} />
        </div>

        {/* status bar */}
        <div className="flex items-center justify-end gap-5 border-t border-white/10 px-4 py-1.5 text-xs text-gray-400">
          {/* Feature 13a: shown only when the code gets close to the Run size limit */}
          {codeChars >= SIZE_WARNING_CHARS && (
            <span
              className={codeChars > MAX_CODE_CHARS ? 'font-medium text-red-400' : 'text-amber-300'}
              title={`Run accepts up to ${MAX_CODE_CHARS.toLocaleString('en-US')} characters`}
            >
              {codeChars.toLocaleString('en-US')} / {MAX_CODE_CHARS.toLocaleString('en-US')} characters
            </span>
          )}
          <span>
            Ln {cursor.line}, Col {cursor.col}
          </span>
          {activeFileId || isViewer ? (
            <span className="rounded px-2 py-1 text-slate-300">{editorLanguage}</span>
          ) : (
            <LanguageSelector language={language} onSelect={onSelect} />
          )}
        </div>
      </section>

      {/* Run Code + Output */}
      <Output
        editorRef={editorRef}
        language={editorLanguage}
        result={result}
        onResult={handleResult}
        isOffline={status === 'offline'}
        codeChars={codeChars}
        runRef={runRef}
        roomSlug={roomSlug}
      />
    </div>
  )
}

export default CodeEditor