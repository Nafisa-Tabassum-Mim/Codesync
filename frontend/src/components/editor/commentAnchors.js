import * as Y from 'yjs'

const toBase64 = (bytes) => {
  let output = ''
  for (const byte of bytes) output += String.fromCharCode(byte)
  return btoa(output)
}

const fromBase64 = (value) => Uint8Array.from(atob(value), (char) => char.charCodeAt(0))

export function createLineAnchor(ydoc, ytext, offset) {
  if (!ydoc || !ytext || !Number.isInteger(offset) || offset < 0 || offset > ytext.length) {
    throw new Error('Unable to anchor this line')
  }
  const position = Y.createRelativePositionFromTypeIndex(ytext, offset, 0)
  return toBase64(Y.encodeRelativePosition(position))
}

export function getCommentLine(ydoc, ytext, comment) {
  if (!ydoc || !ytext || !comment?.anchor) return { state: 'removed', line: null }
  try {
    const relative = Y.decodeRelativePosition(fromBase64(comment.anchor))
    const absolute = Y.createAbsolutePositionFromRelativePosition(relative, ydoc)
    if (!absolute || absolute.type !== ytext) return { state: 'removed', line: null }
    const value = ytext.toString()
    const before = value.slice(0, absolute.index)
    const line = before.split('\n').length
    const currentLine = value.split('\n')[line - 1]
    if (currentLine === undefined) return { state: 'removed', line: null }
    if (currentLine !== comment.line_text) return { state: 'changed', line }
    return { state: 'current', line }
  } catch {
    return { state: 'removed', line: null }
  }
}
