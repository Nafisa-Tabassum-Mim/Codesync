import { Link } from 'react-router-dom'
import { Clock, Code2, Info } from 'lucide-react'
import {
  formatJoinedAgo,
  mergeRecentlyJoined,
} from '../services/inviteLinkService'

const LANG_STYLE = {
  python: 'bg-sky-500/20 text-sky-300',
  javascript: 'bg-yellow-400/20 text-yellow-300',
  typescript: 'bg-blue-500/20 text-blue-300',
  java: 'bg-red-500/20 text-red-300',
}

const RecentlyJoinedRooms = ({ sharedRooms = [], onShowInfo }) => {
  const recentRooms = mergeRecentlyJoined(sharedRooms)

  return (
    <section className="rounded-xl border border-white/10 bg-white/[0.03] p-5">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="flex items-center gap-2 font-semibold text-white">
          <Clock size={16} className="text-orange-300" />
          Recently Joined
        </h2>
        {recentRooms.length > 0 && (
          <span className="text-xs text-gray-400">{recentRooms.length}</span>
        )}
      </div>

      {recentRooms.length === 0 ? (
        <p className="py-4 text-center text-sm text-gray-400">
          No recently joined rooms yet.
        </p>
      ) : (
        <ul className="space-y-2.5">
          {recentRooms.map((room) => (
            <li
              key={room.slug}
              className="flex items-center gap-3 rounded-lg border border-white/5 bg-white/[0.04] px-3 py-2.5 transition hover:border-orange-400/35"
            >
              <span
                className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${
                  LANG_STYLE[room.language] || 'bg-white/10 text-white'
                }`}
              >
                <Code2 size={16} />
              </span>

              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-white">{room.name}</p>
                <p className="truncate text-xs text-gray-400">
                  {room.owner_name ? `by ${room.owner_name} · ` : ''}
                  {formatJoinedAgo(room.last_joined_at || room.joined_at)}
                </p>
                {room.description && (
                  <p className="mt-0.5 truncate text-[11px] text-gray-500">
                    {room.description}
                  </p>
                )}
              </div>

              {onShowInfo && (
                <button
                  type="button"
                  title="Room info"
                  onClick={() => onShowInfo(room)}
                  className="shrink-0 rounded-lg border border-white/10 p-1.5 text-gray-300 hover:border-orange-400/50 hover:text-orange-200"
                >
                  <Info size={14} />
                </button>
              )}

              <Link
                to={`/room/${room.slug}`}
                className="shrink-0 rounded-lg bg-orange-400 px-3 py-1.5 text-xs font-semibold text-[#1a1208] hover:bg-orange-300"
              >
                Open
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export default RecentlyJoinedRooms
