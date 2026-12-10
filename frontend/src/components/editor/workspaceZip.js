const encoder = new TextEncoder()

const crcTable = new Uint32Array(256)
for (let n = 0; n < 256; n++) {
  let value = n
  for (let bit = 0; bit < 8; bit++) value = value & 1 ? (value >>> 1) ^ 0xedb88320 : value >>> 1
  crcTable[n] = value >>> 0
}

function crc32(bytes) {
  let value = 0xffffffff
  for (const byte of bytes) value = crcTable[(value ^ byte) & 255] ^ (value >>> 8)
  return (value ^ 0xffffffff) >>> 0
}

function validName(value) {
  if (typeof value !== 'string' || !value.trim() || value.length > 100 ||
    // eslint-disable-next-line no-control-regex -- block invisible characters in names
    value === '.' || value === '..' || /[\\/:*?"<>|\x00-\x1f]/.test(value) ||
    value.endsWith('.') || value.endsWith(' ')) {
    throw new Error('A file or folder has an invalid name. Rename it before exporting.')
  }
  return value
}

function getEntries(ydoc, mainFileName) {
  const folders = ydoc.getMap('workspaceFolders')
  const files = ydoc.getMap('workspaceFiles')
  const paths = new Map()
  const visiting = new Set()

  function folderPath(id) {
    if (paths.has(id)) return paths.get(id)
    if (visiting.has(id)) throw new Error('Invalid folder structure. Cannot export ZIP.')
    const folder = folders.get(id)
    if (!folder) throw new Error('A file refers to a missing folder. Cannot export ZIP.')
    visiting.add(id)
    const parentId = folder.get('parentId') ?? null
    const parent = parentId === null ? '' : folderPath(parentId)
    const path = `${parent}${validName(folder.get('name'))}/`
    paths.set(id, path)
    visiting.delete(id)
    return path
  }

  const entries = []
  const used = new Set()
  function add(path, content, directory = false) {
    const key = (directory ? path.slice(0, -1) : path).toLowerCase()
    if (used.has(key)) throw new Error(`Two items have the same export path: ${path}`)
    used.add(key)
    entries.push({ path, content: directory ? new Uint8Array(0) : encoder.encode(content), directory })
  }

  for (const [id] of folders.entries()) add(folderPath(id), '', true)
  add(validName(mainFileName), ydoc.getText('text').toString())
  for (const file of files.values()) {
    const folderId = file.get('folderId') ?? null
    const parent = folderId === null ? '' : folderPath(folderId)
    const content = file.get('content')
    if (!content || typeof content.toString !== 'function') {
      throw new Error('A workspace file has invalid content. Cannot export ZIP.')
    }
    add(parent + validName(file.get('name')), content.toString())
  }
  return entries.sort((a, b) => a.path.localeCompare(b.path))
}

function dosTime(date) {
  const year = Math.max(1980, Math.min(2107, date.getFullYear()))
  const day = (year - 1980) << 9 | (date.getMonth() + 1) << 5 | date.getDate()
  const time = date.getHours() << 11 | date.getMinutes() << 5 | Math.floor(date.getSeconds() / 2)
  return { day, time }
}

function put16(view, position, value) { view.setUint16(position, value, true) }
function put32(view, position, value) { view.setUint32(position, value >>> 0, true) }

function createZip(entries) {
  const local = []
  const central = []
  const { day, time } = dosTime(new Date())
  let offset = 0
  for (const entry of entries) {
    const filename = encoder.encode(entry.path)
    const data = entry.content
    const checksum = crc32(data)
    if (filename.length > 65535) throw new Error('Export path is too long.')
    const header = new Uint8Array(30 + filename.length)
    const h = new DataView(header.buffer)
    put32(h, 0, 0x04034b50)
    put16(h, 4, 20)
    put16(h, 6, 0x0800)
    put16(h, 8, 0)
    put16(h, 10, time)
    put16(h, 12, day)
    put32(h, 14, checksum)
    put32(h, 18, data.length)
    put32(h, 22, data.length)
    put16(h, 26, filename.length)
    header.set(filename, 30)
    local.push(header, data)

    const record = new Uint8Array(46 + filename.length)
    const c = new DataView(record.buffer)
    put32(c, 0, 0x02014b50)
    put16(c, 4, 20)
    put16(c, 6, 20)
    put16(c, 8, 0x0800)
    put16(c, 10, 0)
    put16(c, 12, time)
    put16(c, 14, day)
    put32(c, 16, checksum)
    put32(c, 20, data.length)
    put32(c, 24, data.length)
    put16(c, 28, filename.length)
    put32(c, 38, entry.directory ? 0x10 : 0)
    put32(c, 42, offset)
    record.set(filename, 46)
    central.push(record)
    offset += header.length + data.length
  }

  const centralSize = central.reduce((sum, record) => sum + record.length, 0)
  const ending = new Uint8Array(22)
  const e = new DataView(ending.buffer)
  put32(e, 0, 0x06054b50)
  put16(e, 8, entries.length)
  put16(e, 10, entries.length)
  put32(e, 12, centralSize)
  put32(e, 16, offset)
  const output = new Uint8Array(offset + centralSize + ending.length)
  let cursor = 0
  for (const part of [...local, ...central, ending]) {
    output.set(part, cursor)
    cursor += part.length
  }
  return output
}

export function createWorkspaceZip(ydoc, mainFileName) {
  const entries = getEntries(ydoc, mainFileName)
  return createZip(entries)
}
