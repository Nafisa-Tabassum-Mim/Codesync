import { Link } from 'react-router-dom'
import {
  Activity,
  ArrowRight,
  Bot,
  Code2,
  Container,
  Database,
  Gauge,
  GitMerge,
  History,
  KeyRound,
  LayoutDashboard,
  ListChecks,
  Lock,
  MessageSquare,
  MessagesSquare,
  Mic,
  MousePointer2,
  RefreshCw,
  Share2,
  ShieldAlert,
  Undo2,
  UserCheck,
  UserCircle,
  WifiOff,
  FolderTree,
  Bookmark,
  BarChart3,
} from 'lucide-react'

// status: 'live' | 'soon'
const sections = [
  {
    title: 'Editor',
    blurb: 'A full-featured editor that feels like your desktop IDE.',
    features: [
      {
        icon: Code2,
        name: 'Monaco editor',
        desc: 'Syntax highlighting, autocomplete, indentation, themes, and language selection.',
        status: 'live',
      },
      {
        icon: FolderTree,
        name: 'Multi-file workspace',
        desc: 'Files and folders shared by everyone in the room, with upload and zip download.',
        status: 'live',
      },
      {
        icon: Undo2,
        name: 'Per-user undo / redo',
        desc: 'Undo only your own changes without touching what teammates typed.',
        status: 'live',
      },
      {
        icon: Bookmark,
        name: 'Snippets',
        desc: 'Save pieces of code you use often and insert them in any room.',
        status: 'live',
      },
    ],
  },
  {
    title: 'Collaboration',
    blurb: 'Edit together without conflicts or overwrites.',
    features: [
      {
        icon: GitMerge,
        name: 'Conflict-free editing',
        desc: 'CRDT-based sync means concurrent edits always merge to the same result.',
        status: 'live',
      },
      {
        icon: Share2,
        name: 'Shareable rooms',
        desc: 'Unguessable room links, with each room isolated from the others.',
        status: 'live',
      },
      {
        icon: UserCircle,
        name: 'Presence',
        desc: 'See who is connected, each with their own name and color.',
        status: 'live',
      },
      {
        icon: MousePointer2,
        name: 'Live cursors',
        desc: 'Watch teammates’ cursors and selections move in real time.',
        status: 'live',
      },
      {
        icon: Mic,
        name: 'Voice chat',
        desc: 'Talk to your team inside the room while you code.',
        status: 'live',
      },
      {
        icon: MessagesSquare,
        name: 'Room chat',
        desc: 'Send messages to everyone in the room without leaving the editor.',
        status: 'live',
      },
      {
        icon: MessageSquare,
        name: 'Line comments',
        desc: 'Leave a comment on a line of code and reply to it, like a code review.',
        status: 'live',
      },
      {
        icon: Activity,
        name: 'Activity feed',
        desc: 'See who joined, edited files, and saved or restored versions, and when.',
        status: 'live',
      },
    ],
  },
  {
    title: 'Execution',
    blurb: 'Run Python, JavaScript, TypeScript, and Java safely.',
    features: [
      {
        icon: Container,
        name: 'Sandboxed runs',
        desc: 'Every run happens in an isolated Docker container with no network access.',
        status: 'live',
      },
      {
        icon: Gauge,
        name: 'Resource limits',
        desc: 'CPU, memory, process, time, and output caps with clear error messages.',
        status: 'live',
      },
      {
        icon: ListChecks,
        name: 'Job queue and stdin',
        desc: 'Queued, running, and completed states, cancellation, and an input box.',
        status: 'live',
      },
      {
        icon: ShieldAlert,
        name: 'Abuse protection',
        desc: 'Size limits, rate limits, and safe handling of untrusted code.',
        status: 'live',
      },
      {
        icon: Bot,
        name: 'AI error explanations',
        desc: 'When a run fails, AI explains the error in plain words and suggests a fix.',
        status: 'live',
      },
    ],
  },
  {
    title: 'Reliability',
    blurb: 'Your work survives refreshes, outages, and restarts.',
    features: [
      {
        icon: WifiOff,
        name: 'Offline editing',
        desc: 'Keep typing without a connection. Changes sync when you are back.',
        status: 'live',
      },
      {
        icon: RefreshCw,
        name: 'Auto resync',
        desc: 'Recover from refreshes, network drops, and server restarts without losing edits.',
        status: 'live',
      },
      {
        icon: Database,
        name: 'Persistent rooms',
        desc: 'Snapshots are saved, so a room comes back after a restart.',
        status: 'live',
      },
      {
        icon: History,
        name: 'Version history',
        desc: 'Browse earlier snapshots and restore any version.',
        status: 'live',
      },
    ],
  },
  {
    title: 'Accounts and access',
    blurb: 'Control who can see and change your code.',
    features: [
      {
        icon: KeyRound,
        name: 'Accounts',
        desc: 'Sign up with email and password, with secure sessions.',
        status: 'live',
      },
      {
        icon: LayoutDashboard,
        name: 'My Rooms',
        desc: 'A dashboard of every room you own or joined.',
        status: 'live',
      },
      {
        icon: Lock,
        name: 'Permissions',
        desc: 'Read-only and edit links, roles, and room passwords checked on the server.',
        status: 'live',
      },
      {
        icon: UserCheck,
        name: 'Join requests',
        desc: 'The owner admits or denies each new person, and can remove members.',
        status: 'live',
      },
    ],
  },
  {
    title: 'Scale',
    blurb: 'Built to handle many rooms and many users.',
    features: [
      {
        icon: BarChart3,
        name: 'Live server stats',
        desc: 'Open rooms, connections, and the run queue, reported live for load testing.',
        status: 'live',
      },
    ],
  },
]

const badge = {
  live: 'border-emerald-400/40 bg-emerald-500/10 text-emerald-300',
  soon: 'border-white/15 bg-white/5 text-gray-400',
}

const FeatureCard = ({ icon: Icon, name, desc, status }) => (
  <div className="group rounded-xl border border-white/10 bg-white/[0.03] p-5 transition hover:border-orange-50/40 hover:bg-orange-300/5">
    <div className="mb-4 flex items-start justify-between">
      <span className="rounded-lg bg-orange-300/15 p-2.5 text-orange-50">
        <Icon size={20} />
      </span>
      <span className={`rounded-full border px-2.5 py-0.5 text-[11px] ${badge[status]}`}>
        {status === 'live' ? 'Available' : 'Coming soon'}
      </span>
    </div>
    <h3 className="font-semibold text-white">{name}</h3>
    <p className="mt-1.5 text-sm leading-relaxed text-gray-400">{desc}</p>
  </div>
)

const Features = () => {
  return (
    <div className="mx-auto max-w-7xl px-6 pb-24 pt-10">
      {/* heading */}
      <div className="mx-auto max-w-2xl text-center">
        <h1 className="mt-6 text-4xl font-extrabold leading-tight md:text-5xl">
          Everything you need to{' '}
          <span className="bg-gradient-to-r from-orange-300 to-blue-300 bg-clip-text text-transparent">
            code together
          </span>
        </h1>
        <p className="mt-5 text-gray-300">
          From a fast editor to safe code execution, CodeSync covers the whole
          workflow for teams, classrooms, and interviews.
        </p>
      </div>

      {/* sections */}
      <div className="mt-16 space-y-16">
        {sections.map((section) => (
          <section key={section.title}>
            <div className="mb-6">
              <h2 className="text-2xl font-bold">{section.title}</h2>
              <p className="mt-1 text-sm text-gray-400">{section.blurb}</p>
            </div>
            <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
              {section.features.map((f) => (
                <FeatureCard key={f.name} {...f} />
              ))}
            </div>
          </section>
        ))}
      </div>

      {/* call to action */}
      <div className="mt-20 rounded-2xl border border-orange-300/30 bg-gradient-to-r from-orange-400/20 to-orange-400/20 px-6 py-12 text-center">
        <h2 className="text-3xl font-bold">Ready to code together?</h2>
        <p className="mt-2 text-gray-300">Create a room and invite your team in seconds.</p>
        <Link
          to="/register"
          className="mt-6 inline-flex items-center gap-2 rounded-lg bg-orange-400 px-6 py-3 font-medium text-white shadow-lg shadow-orange-400/30 hover:bg-orange-300"
        >
          <ArrowRight size={18} /> Get Started Free
        </Link>
      </div>
    </div>
  )
}


export default Features