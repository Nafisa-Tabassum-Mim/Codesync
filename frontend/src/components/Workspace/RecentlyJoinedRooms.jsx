import { Link } from 'react-router-dom'
import { Clock, Code2, Info, Users } from 'lucide-react'
import { formatRelativeTime, LANG_BADGE_STYLES } from '../services/sharedRoomsService'

const RecentlyJoinedRooms = ({ rooms = [], loading = false, onShowInfo }) => {
  if (loading) {
    return (
      <section className="rounded-xl border border-white/10 bg-white/[0.02] p-4">
        <h2 className="text-sm font-semibold text-gray-200">Recently Joined Rooms</h2>
        <p className="mt-3 text-xs text-gray-400">Loading recently joined rooms...</p>
      </section>
    )
  }

  if (rooms.length === 0) return null

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-gray-200">
          <Clock size={15} className="text-orange-300" />
          Recently Joined Rooms
        </h2>
        <span className="text-xs text-gray-400">{rooms.length} recent</span>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {rooms.map((room) => (
          <div
            key={room.id}
            className="flex flex-col justify-between rounded-xl border border-white/10 bg-white/[0.03] p-4 transition hover:border-orange-400/40"
          >
            <div className="flex items-start gap-3">
              <span
                className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg ${
                  LANG_BADGE_STYLES[room.language] || 'bg-white/10 text-white'
                }`}
              >
                <Code2 size={18} />
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium text-white">{room.name}</p>
                <p className="mt-0.5 truncate text-xs text-gray-400">
                  by {room.owner_name} · <span className="capitalize">{room.language}</span>
                </p>
              </div>
            </div>

            <div className="mt-4 flex items-center justify-between border-t border-white/10 pt-3 text-xs">
              <div className="flex items-center gap-3 text-gray-400">
                <span className="inline-flex items-center gap-1 text-sky-300">
                  <Users size={13} /> {room.member_count}
                </span>
                <span>{formatRelativeTime(room.last_accessed_at || room.joined_at)}</span>
              </div>

              <div className="flex items-center gap-1.5">
                {onShowInfo && (
                  <button
                    type="button"
                    onClick={() => onShowInfo(room)}
                    title="Room information"
                    className="rounded-md border border-white/10 p-1.5 text-gray-300 hover:border-blue-400/50 hover:text-white"
                  >
                    <Info size={14} />
                  </button>
                )}
                <Link
                  to={`/room/${room.slug}`}
                  className="rounded-md bg-orange-400 px-3 py-1 font-semibold text-[#1a1208] hover:bg-orange-300"
                >
                  Open
                </Link>
              </div>
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}

export default RecentlyJoinedRooms
