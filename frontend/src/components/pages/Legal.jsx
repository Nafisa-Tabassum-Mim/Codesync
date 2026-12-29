import { Link } from 'react-router-dom'

// Privacy Policy, Terms of Service and "page not found", linked from the footer

const LegalPage = ({ title, updated, sections }) => (
  <div className="mx-auto max-w-3xl px-6 pb-24 pt-10">
    <h1 className="mt-6 text-4xl font-extrabold">{title}</h1>
    <p className="mt-2 text-sm text-gray-400">Last updated {updated}</p>
    <p className="mt-6 leading-relaxed text-gray-300">
      CodeSync is a student project made for CSE470 at BRAC University. It is not a
      commercial service.
    </p>
    <div className="mt-10 space-y-8">
      {sections.map((s) => (
        <section key={s.heading}>
          <h2 className="text-xl font-bold">{s.heading}</h2>
          <ul className="mt-3 list-disc space-y-2 pl-5 leading-relaxed text-gray-300">
            {s.points.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  </div>
)

const privacySections = [
  {
    heading: 'What we store',
    points: [
      'Your name, email address and password. The password is stored only as a secure hash (Argon2), never as plain text.',
      'The rooms you create or join, the code and files in them, saved versions, chat messages, comments, notes and snippets.',
      'Who is a member of each room, their role, and a log of room activity such as joins, edits and saved versions.',
    ],
  },
  {
    heading: 'How it is used',
    points: [
      'Only to run CodeSync: to sync your edits, show your room to its members and keep your work after a restart.',
      'Your code runs in an isolated container that has no network access and is deleted after the run.',
      'When you press "Explain error", the code and its output are sent to Groq, an AI service, to write the explanation. They are not stored by CodeSync.',
    ],
  },
  {
    heading: 'Who can see it',
    points: [
      'Everything in a room can be seen by the members of that room. Your name is shown to them, and the room owner can also see your email.',
      'We do not sell or share your data, and there are no ads or trackers.',
    ],
  },
  {
    heading: 'Cookies and your browser',
    points: [
      'A sign-in cookie keeps you logged in. It is not used for anything else.',
      'Your browser keeps a copy of rooms you opened, so you can keep typing offline, and a short list of rooms you joined recently.',
    ],
  },
  {
    heading: 'Deleting your data',
    points: [
      'Room owners can delete a room at any time. Rooms that nobody opens for 90 days may be removed.',
      'To have your account removed, open an issue on the project\u2019s GitHub page.',
    ],
  },
]

const termsSections = [
  {
    heading: 'Using CodeSync',
    points: [
      'CodeSync is free to use for learning, teaching and working together on code.',
      'You are responsible for the code you write and run, and for who you invite into your rooms.',
      'Keep your password and room links private. Anyone with an edit link can ask to join your room.',
    ],
  },
  {
    heading: 'What is not allowed',
    points: [
      'Code meant to harm the service or other people, such as attacks, malware or attempts to break out of the sandbox.',
      'Using CodeSync to store or share content that is illegal or that you have no right to share.',
      'Trying to get around the limits on runs, file sizes or AI requests.',
    ],
  },
  {
    heading: 'Limits',
    points: [
      'Code runs have time, memory, process and output limits, and a limit on how many runs you can start at once.',
      'AI explanations have a daily limit.',
      'A room holds up to 20 people at the same time.',
    ],
  },
  {
    heading: 'No guarantee',
    points: [
      'CodeSync is provided as it is, without any warranty. It may be offline or change at any time.',
      'Keep your own copy of important work. Use version history or download your files.',
      'We may remove rooms or accounts that break these terms.',
    ],
  },
]

export const Privacy = () => (
  <LegalPage title="Privacy Policy" updated="29 December 2026" sections={privacySections} />
)

export const Terms = () => (
  <LegalPage title="Terms of Service" updated="29 December 2026" sections={termsSections} />
)

// Shown for any address that does not exist, instead of the router's error screen
export const NotFound = () => (
  <div className="flex min-h-screen flex-col items-center justify-center bg-[#070611] px-6 text-center text-white">
    <p className="bg-gradient-to-r from-orange-300 to-blue-300 bg-clip-text text-7xl font-extrabold text-transparent">
      404
    </p>
    <h1 className="mt-4 text-2xl font-bold">Page not found</h1>
    <p className="mt-2 text-gray-400">This page does not exist or has moved.</p>
    <Link
      to="/"
      className="mt-8 rounded-lg bg-orange-400 px-6 py-3 font-medium text-white shadow-lg shadow-orange-400/30 hover:bg-orange-300"
    >
      Back to home
    </Link>
  </div>
)
