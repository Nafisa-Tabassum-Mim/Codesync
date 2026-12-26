import { spawn, spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const rootDir = path.resolve(__dirname, '..')
const backendDir = path.join(rootDir, 'backend')
const isWin = process.platform === 'win32'

const venvPython = isWin
  ? path.join(backendDir, 'venv', 'Scripts', 'python.exe')
  : path.join(backendDir, 'venv', 'bin', 'python')

function canRun(cmd, args = ['--version']) {
  const res = spawnSync(cmd, args, { stdio: 'ignore' })
  return res.status === 0
}

function findPython() {
  if (existsSync(venvPython) && canRun(venvPython)) {
    return venvPython
  }
  const candidates = isWin ? ['python', 'py', 'python3'] : ['python3', 'python']
  for (const cmd of candidates) {
    if (canRun(cmd)) return cmd
  }
  return null
}

const python = findPython()
if (!python) {
  console.error('Could not find a working Python interpreter. Install Python 3.10+ and run pip install -r backend/requirements.txt.')
  process.exit(1)
}

const port = process.env.PORT || '5000'
const host = process.env.HOST || '127.0.0.1'
console.log(`Starting CodeSync backend on http://${host}:${port} using ${python}`)

const child = spawn(
  python,
  ['-m', 'uvicorn', 'main:app', '--reload', '--host', host, '--port', port],
  {
    cwd: backendDir,
    stdio: 'inherit',
    env: process.env,
  },
)

child.on('error', (err) => {
  console.error('Failed to start backend server:', err.message)
  process.exit(1)
})

child.on('exit', (code, signal) => {
  if (signal) process.kill(process.pid, signal)
  process.exit(code ?? 0)
})
