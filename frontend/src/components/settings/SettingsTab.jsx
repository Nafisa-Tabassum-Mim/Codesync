import { useState } from 'react'
import { toast } from 'react-toastify'
import { Check, Eye, EyeOff, KeyRound, Mail, User, X } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { changeEmail, changeName, changePassword } from '../services/accountService'
import { PASSWORD_RULES, passwordOk } from './passwordRules'

// Feature 13c: change your name, email (needs your password) and password

const INPUT =
  'w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm text-white placeholder-gray-500 outline-none focus:border-orange-400'
const SAVE =
  'rounded-lg bg-orange-400 px-4 py-2 text-sm font-semibold text-[#1a1208] hover:bg-orange-300 disabled:cursor-not-allowed disabled:opacity-50'

const Card = ({ icon: Icon, title, text, children }) => (
  <section className="rounded-xl border border-white/10 bg-white/[0.03] p-5">
    <div className="mb-4 flex items-start gap-3">
      <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-orange-400/15 text-orange-300">
        <Icon size={18} />
      </span>
      <div>
        <h2 className="font-semibold">{title}</h2>
        <p className="text-sm text-gray-400">{text}</p>
      </div>
    </div>
    {children}
  </section>
)

const Field = ({ id, label, children }) => (
  <div>
    <label htmlFor={id} className="mb-1.5 block text-sm text-gray-300">
      {label}
    </label>
    {children}
  </div>
)

const PasswordInput = ({ id, value, onChange, autoComplete }) => {
  const [shown, setShown] = useState(false)
  return (
    <div className="relative">
      <input
        id={id}
        type={shown ? 'text' : 'password'}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        autoComplete={autoComplete}
        maxLength={128}
        className={`${INPUT} pr-10`}
      />
      <button
        type="button"
        onClick={() => setShown((s) => !s)}
        aria-label={shown ? 'Hide password' : 'Show password'}
        title={shown ? 'Hide password' : 'Show password'}
        className="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-gray-400 hover:text-orange-200"
      >
        {shown ? <EyeOff size={16} /> : <Eye size={16} />}
      </button>
    </div>
  )
}

const ErrorText = ({ children }) =>
  children ? <p className="text-sm text-red-400">{children}</p> : null

function NameForm() {
  const { user, updateUser } = useAuth()
  const [name, setName] = useState(user.name)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const trimmed = name.trim()
  const valid = trimmed.length >= 2 && trimmed.length <= 100

  const save = async (e) => {
    e.preventDefault()
    setSaving(true)
    setError('')
    try {
      const updated = await changeName(trimmed)
      updateUser(updated)
      setName(updated.name)
      toast.success('Name updated')
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Card icon={User} title="Name" text="How other people see you in rooms and the activity feed.">
      <form onSubmit={save} className="space-y-3">
        <Field id="settings-name" label="Your name">
          <input
            id="settings-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={100}
            autoComplete="name"
            className={INPUT}
          />
        </Field>
        {!valid && trimmed.length > 0 && <ErrorText>Name must be 2 to 100 characters.</ErrorText>}
        <ErrorText>{error}</ErrorText>
        <button type="submit" disabled={saving || !valid || trimmed === user.name} className={SAVE}>
          {saving ? 'Saving...' : 'Save name'}
        </button>
      </form>
    </Card>
  )
}

function EmailForm() {
  const { user, updateUser } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const save = async (e) => {
    e.preventDefault()
    setSaving(true)
    setError('')
    try {
      const updated = await changeEmail(email.trim(), password)
      updateUser(updated)
      setEmail('')
      setPassword('')
      toast.success('Email updated. Use it the next time you log in.')
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Card icon={Mail} title="Email" text="You log in with this email. Changing it needs your password.">
      <p className="mb-3 text-sm text-gray-300">
        Current email: <span className="font-medium text-white">{user.email}</span>
      </p>
      <form onSubmit={save} className="space-y-3">
        <Field id="settings-email" label="New email">
          <input
            id="settings-email"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            maxLength={255}
            autoComplete="email"
            className={INPUT}
          />
        </Field>
        <Field id="settings-email-password" label="Your password">
          <PasswordInput
            id="settings-email-password"
            value={password}
            onChange={setPassword}
            autoComplete="current-password"
          />
        </Field>
        <ErrorText>{error}</ErrorText>
        <button type="submit" disabled={saving || !email.trim() || !password} className={SAVE}>
          {saving ? 'Saving...' : 'Change email'}
        </button>
      </form>
    </Card>
  )
}

function PasswordForm() {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const strong = passwordOk(next)
  const matches = next === confirm
  const different = next !== current
  const ready = current && strong && confirm && matches && different

  const save = async (e) => {
    e.preventDefault()
    setSaving(true)
    setError('')
    try {
      await changePassword(current, next, confirm)
      setCurrent('')
      setNext('')
      setConfirm('')
      toast.success('Password changed')
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Card icon={KeyRound} title="Password" text="Type your current password, then the new one twice.">
      <form onSubmit={save} className="space-y-3">
        <Field id="settings-current-password" label="Current password">
          <PasswordInput
            id="settings-current-password"
            value={current}
            onChange={setCurrent}
            autoComplete="current-password"
          />
        </Field>
        <Field id="settings-new-password" label="New password">
          <PasswordInput
            id="settings-new-password"
            value={next}
            onChange={setNext}
            autoComplete="new-password"
          />
        </Field>
        <ul className="space-y-1 text-sm" aria-label="Password rules">
          {PASSWORD_RULES.map((rule) => {
            const ok = rule.test(next)
            return (
              <li key={rule.id} className={`flex items-center gap-2 ${ok ? 'text-emerald-300' : 'text-gray-400'}`}>
                {ok ? <Check size={14} /> : <X size={14} />} {rule.label}
              </li>
            )
          })}
        </ul>
        <Field id="settings-confirm-password" label="New password again">
          <PasswordInput
            id="settings-confirm-password"
            value={confirm}
            onChange={setConfirm}
            autoComplete="new-password"
          />
        </Field>
        {confirm && !matches && <ErrorText>The new passwords do not match.</ErrorText>}
        {next && current && !different && (
          <ErrorText>Choose a password that is different from your current one.</ErrorText>
        )}
        <ErrorText>{error}</ErrorText>
        <button type="submit" disabled={saving || !ready} className={SAVE}>
          {saving ? 'Saving...' : 'Change password'}
        </button>
      </form>
    </Card>
  )
}

const SettingsTab = () => (
  <div>
    <h1 className="text-2xl font-bold">Settings</h1>
    <p className="mt-1 text-sm text-gray-400">Change your name, email and password.</p>
    <div className="mt-6 grid max-w-3xl gap-4">
      <NameForm />
      <EmailForm />
      <PasswordForm />
    </div>
  </div>
)

export default SettingsTab
