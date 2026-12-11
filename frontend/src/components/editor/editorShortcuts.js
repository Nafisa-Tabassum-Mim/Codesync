// Feature 13d: keyboard shortcuts, download and copy for the open file.

// Ctrl+Enter (Cmd+Enter on a Mac) runs the code
export function isRunShortcut(e) {
  return (e.ctrlKey || e.metaKey) && !e.altKey && e.key === 'Enter'
}

// Ctrl+S (Cmd+S) downloads the open file instead of the browser's "Save page"
export function isSaveShortcut(e) {
  return (e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key?.toLowerCase() === 's'
}

// A name that is safe to save on any computer: no folders, no characters
// Windows refuses, and never empty.
export function safeFileName(name, fallback = 'main.txt') {
  const cleaned = String(name ?? '')
    .split(/[\\/]/)
    .pop()
    .replace(/[<>:"|?*\u0000-\u001f]/g, '_') // eslint-disable-line no-control-regex -- block invisible characters in names
    .replace(/^[.\s]+|[.\s]+$/g, '')
  return cleaned || fallback
}

export function downloadTextFile(name, text) {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = safeFileName(name)
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

// The editor's right-click "Paste" runs Monaco's paste command, which does
// nothing in Chrome (only Ctrl+V works, because the browser handles that one).
// This replaces that command with one that reads the clipboard itself.
// Returns a disposable; Ctrl+V is not affected.
export function fixContextMenuPaste(monaco, editor, onBlocked) {
  return monaco.editor.registerCommand('editor.action.clipboardPasteAction', async () => {
    if (editor.getOption(monaco.editor.EditorOption.readOnly)) return
    let text
    try {
      text = await navigator.clipboard.readText()
    } catch {
      onBlocked?.() // no permission, or a page served over plain http
      return
    }
    if (!text) return
    editor.focus()
    editor.trigger('contextmenu', 'paste', { text })
  })
}
