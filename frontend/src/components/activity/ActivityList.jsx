import { FileMinus, FilePen, FilePlus, Languages, Pencil, Plus, RotateCcw, Save, UserPlus } from 'lucide-react'
import { describeActivity, timeAgo } from './activityText.js'

// Feature 13f: the rows of an activity feed (used on the dashboard and in a room)

const ICONS = {
  edited: Pencil,
  file_created: FilePlus,
  file_renamed: FilePen,
  file_deleted: FileMinus,
  language: Languages,
  version_saved: Save,
  version_restored: RotateCcw,
  joined: UserPlus,
  created: Plus,
}

const TONES = {
  ok: 'bg-emerald-400/15 text-emerald-300',
  error: 'bg-red-400/15 text-red-300',
  warn: 'bg-amber-400/15 text-amber-300',
  neutral: 'bg-orange-400/15 text-orange-300',
}

const RESULT_TONES = {
  ok: 'text-emerald-300',
  error: 'text-red-300',
  warn: 'text-amber-200',
  neutral: 'text-gray-400',
}

const ActivityList = ({ items, showRoom = true, onOpenRoom, emptyText = 'No activity yet.' }) => {
  if (!items.length) {
    return (
      <p className="rounded-lg border border-dashed border-white/15 py-10 text-center text-sm text-gray-400">
        {emptyText}
      </p>
    )
  }
  return (
    <ul className="space-y-2">
      {items.map((item) => {
        const { who, action, result, tone } = describeActivity(item)
        const Icon = ICONS[item.kind] ?? Pencil
        return (
          <li key={item.id} className="flex items-start gap-3 rounded-lg bg-white/[0.04] px-3 py-2.5">
            <span className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full ${TONES[tone]}`}>
              <Icon size={15} />
            </span>
            <div className="min-w-0 flex-1 text-sm">
              <p className="break-words">
                <span className="font-medium text-white">{who}</span> {action}
                {result && <span className={RESULT_TONES[tone]}> · {result}</span>}
              </p>
              <p className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-gray-400">
                <span title={new Date(item.at).toLocaleString()}>{timeAgo(item.at)}</span>
                {showRoom && (
                  // every row says which room it is from, so it never reads like a site-wide notice
                  <button
                    type="button"
                    onClick={() => onOpenRoom?.(item.room.slug)}
                    title={`Open "${item.room.name}"`}
                    className="max-w-[14rem] truncate rounded-full bg-white/10 px-2 py-0.5 text-gray-200 hover:bg-orange-400/20 hover:text-orange-200"
                  >
                    {item.room.name}
                  </button>
                )}
              </p>
            </div>
          </li>
        )
      })}
    </ul>
  )
}

export default ActivityList
