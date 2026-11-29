import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { toast } from 'react-toastify'
import {
  Activity,
  ArrowUpDown,
  Code2,
  Copy,
  Info,
  Search,
  Users,
} from 'lucide-react'
import { copyText, inviteUrl } from '../services/roomService'
import {
  formatRelativeTime,
  getEnhancedSharedRooms,
  getRecentlyJoinedRooms,
  getSharedRecentActivity,
  LANG_BADGE_STYLES,
  SHARED_LANGUAGES,
} from '../services/sharedRoomsService'
import InviteLinkJoinBox from './InviteLinkJoinBox'
import RecentlyJoinedRooms from './RecentlyJoinedRooms'
import RoomInfoModal from './RoomInfoModal'

const SharedWithMePanel = ({ navigateOnJoin = false }) => {
  const navigate = useNavigate()

  const [query, setQuery] = useState('')
  const [language, setLanguage] = useState('all')
  const [sortBy, setSortBy] = useState('recent')

  const [rooms, setRooms] = useState([])
  const [totalRooms, setTotalRooms] = useState(0)
  const [recentRooms, setRecentRooms] = useState([])
  const [activity, setActivity] = useState([])
  const [loadingList, setLoadingList] = useState(true)
  const [loadingRecent, setLoadingRecent] = useState(true)
  const [selectedSlug, setSelectedSlug] = useState(null)

  const loadRecentAndActivity = useCallback(async () => {
    try {
      const [recentRes, activityRes] = await Promise.all([
        getRecentlyJoinedRooms(6),
        getSharedRecentActivity(15),
      ])
      setRecentRooms(recentRes.items || [])
      setActivity(activityRes.items || [])
    } catch (err) {
      toast.error(err.message || 'Could not load recent shared room activity.')
    } finally {
      setLoadingRecent(false)
    }
  }, [])

  const loadSharedList = useCallback(async () => {
    try {
      const res = await getEnhancedSharedRooms({ q: query, language, sortBy })
      setRooms(res.items || [])
      setTotalRooms(res.total ?? (res.items || []).length)
    } catch (err) {
      toast.error(err.message || 'Could not load shared rooms.')
    } finally {
      setLoadingList(false)
    }
  }, [query, language, sortBy])

  useEffect(() => {
    let cancelled = false
    Promise.all([getRecentlyJoinedRooms(6), getSharedRecentActivity(15)])
      .then(([recentRes, activityRes]) => {
        if (cancelled) return
        setRecentRooms(recentRes.items || [])
        setActivity(activityRes.items || [])
      })
      .catch((err) => {
        if (!cancelled) {
          toast.error(err.message || 'Could not load recent shared room activity.')
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingRecent(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    const timer = setTimeout(() => {
      loadSharedList()
    }, 150)
    return () => clearTimeout(timer)
  }, [loadSharedList])

  const handleJoined = (room) => {
    toast.success(`Joined "${room.name}"`)
    loadSharedList()
    loadRecentAndActivity()
    if (navigateOnJoin) {
      navigate(`/room/${room.slug}`)
    }
  }

  const handleCopyInvite = async (room) => {
    if (await copyText(inviteUrl(room.slug))) {
      toast.success('Invite link copied')
    } else {
      toast.error('Could not copy invite link')
    }
  }

  const handleLeftRoom = () => {
    toast.info('You left the shared room')
    loadSharedList()
    loadRecentAndActivity()
  }

  return (
    <div className="space-y-6 text-white">
      {/* 1. Invite Link Paste -> Join Room */}
      <InviteLinkJoinBox onJoined={handleJoined} />

      {/* 2. Recently Joined Rooms */}
      <RecentlyJoinedRooms
        rooms={recentRooms}
        loading={loadingRecent}
        onShowInfo={(room) => setSelectedSlug(room.slug)}
      />

      {/* 3 & 4. Enhanced Shared Rooms List + Recent Activity */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold">
                Shared Rooms{' '}
                <span className="ml-1 text-sm font-normal text-gray-400">
                  ({rooms.length}
                  {totalRooms !== rooms.length ? ` of ${totalRooms}` : ''})
                </span>
              </h2>
              <p className="text-xs text-gray-400">
                Search by room name, owner, or slug and filter by language.
              </p>
            </div>

            <div className="flex items-center gap-2">
              <ArrowUpDown size={14} className="text-gray-400" />
              <select
                aria-label="Sort shared rooms"
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value)}
                className="rounded-lg border border-white/10 bg-[#0d0f1a] px-3 py-1.5 text-xs text-gray-200 outline-none focus:border-orange-400"
              >
                <option value="recent">Recently Joined</option>
                <option value="name">Room Name (A-Z)</option>
                <option value="members">Most Members</option>
                <option value="created">Newest Created</option>
              </select>
            </div>
          </div>

          {/* Search + language filter bar */}
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <div className="relative flex-1">
              <Search
                size={15}
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-gray-500"
              />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search shared rooms or owners..."
                className="w-full rounded-lg border border-white/10 bg-white/5 py-2 pl-9 pr-3 text-sm text-white placeholder-gray-500 outline-none focus:border-orange-400"
              />
            </div>

            <div className="flex flex-wrap gap-1.5">
              {SHARED_LANGUAGES.map((lang) => (
                <button
                  key={lang}
                  type="button"
                  onClick={() => setLanguage(lang)}
                  className={`rounded-lg border px-2.5 py-1.5 text-xs capitalize transition ${
                    language === lang
                      ? 'border-orange-400/50 bg-orange-400/15 text-orange-200'
                      : 'border-white/10 bg-white/[0.02] text-gray-400 hover:text-white'
                  }`}
                >
                  {lang}
                </button>
              ))}
            </div>
          </div>

          {/* Room rows */}
          {loadingList ? (
            <p className="py-10 text-center text-sm text-gray-400">
              Loading shared rooms...
            </p>
          ) : rooms.length === 0 ? (
            <div className="rounded-xl border border-dashed border-white/15 py-10 text-center text-sm text-gray-400">
              {query || language !== 'all'
                ? 'No shared rooms match your search or filter.'
                : 'No rooms shared with you yet. Paste an invite link above to join one.'}
            </div>
          ) : (
            <div className="space-y-3">
              {rooms.map((room) => (
                <div
                  key={room.id}
                  className="flex flex-wrap items-center gap-4 rounded-xl border border-white/10 bg-white/[0.03] px-4 py-3.5 transition hover:border-orange-400/35"
                >
                  <span
                    className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-lg ${
                      LANG_BADGE_STYLES[room.language] || 'bg-white/10 text-white'
                    }`}
                  >
                    <Code2 size={20} />
                  </span>

                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium text-white">{room.name}</p>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-gray-400">
                      <span className="rounded bg-white/5 px-2 py-0.5 capitalize">
                        {room.language}
                      </span>
                      <span>Owner: {room.owner_name}</span>
                      <span>· Joined {formatRelativeTime(room.joined_at)}</span>
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5 text-xs text-sky-300">
                    <Users size={14} />
                    <span>
                      {room.member_count} {room.member_count === 1 ? 'member' : 'members'}
                    </span>
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      title="Room information"
                      onClick={() => setSelectedSlug(room.slug)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 px-3 py-2 text-xs text-gray-300 hover:border-blue-400/50 hover:text-white"
                    >
                      <Info size={14} /> Info
                    </button>
                    <button
                      type="button"
                      title="Copy invite link"
                      onClick={() => handleCopyInvite(room)}
                      className="rounded-lg border border-white/10 p-2 text-gray-300 hover:border-blue-400/50 hover:text-white"
                    >
                      <Copy size={15} />
                    </button>
                    <Link
                      to={`/room/${room.slug}`}
                      className="rounded-lg bg-orange-400 px-4 py-2 text-xs font-semibold text-[#1a1208] hover:bg-orange-300"
                    >
                      Open
                    </Link>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Recent Activity Feed */}
        <aside className="rounded-xl border border-white/10 bg-white/[0.03] p-4">
          <div className="mb-3 flex items-center gap-2">
            <Activity size={16} className="text-orange-300" />
            <h2 className="text-sm font-semibold">Recent Shared Activity</h2>
          </div>

          {activity.length === 0 ? (
            <p className="py-6 text-center text-xs text-gray-400">
              No shared room activity yet.
            </p>
          ) : (
            <ul className="space-y-2.5">
              {activity.map((item) => (
                <li
                  key={item.id}
                  className="rounded-lg border border-white/5 bg-white/[0.03] px-3 py-2.5 text-xs"
                >
                  <p className="text-gray-200">
                    <span className="font-medium text-orange-300">{item.actor_name}</span>{' '}
                    {item.action}{' '}
                    <Link
                      to={`/room/${item.room_slug}`}
                      className="font-medium text-sky-300 hover:underline"
                    >
                      {item.room_name}
                    </Link>
                  </p>
                  <div className="mt-1 flex items-center justify-between text-[11px] text-gray-400">
                    <span>{item.detail || item.language}</span>
                    <span>{formatRelativeTime(item.timestamp)}</span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </aside>
      </div>

      {selectedSlug && (
        <RoomInfoModal
          slug={selectedSlug}
          onClose={() => setSelectedSlug(null)}
          onLeftRoom={handleLeftRoom}
        />
      )}
    </div>
  )
}

export default SharedWithMePanel
