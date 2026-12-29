import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Link } from 'react-router-dom'
import { ArrowRight, History, Languages, Play, ShieldCheck, Users, X } from 'lucide-react'
import editorPreview from '../../assets/editor-preview.png'

const features = [
  { icon: Users, title: 'Real-time', sub: 'Collaboration' },
  { icon: Languages, title: 'Multi-language', sub: 'Support' },
  { icon: ShieldCheck, title: 'Secure & Isolated', sub: 'Execution' },
  { icon: History, title: 'Version History', sub: '& More' },
]

// 20 second demo with music, in a popup
const DemoVideo = ({ onClose }) => {
  const videoRef = useRef(null)

  // The click that opened the popup lets the browser play it with sound. If a
  // browser still refuses, play it muted (the controls can turn sound on).
  useEffect(() => {
    const video = videoRef.current
    if (!video) return
    video.play().catch(() => {
      video.muted = true
      video.play().catch(() => {})
    })
  }, [])

  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  // on <body>, so the dark backdrop also covers the top navigation bar
  return createPortal(
    <div
      role="dialog"
      aria-label="CodeSync demo video"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4"
      onMouseDown={onClose}
    >
      <div className="relative w-full max-w-6xl" onMouseDown={(e) => e.stopPropagation()}>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close demo"
          className="absolute -top-10 right-0 rounded-lg p-1.5 text-gray-300 hover:bg-white/10 hover:text-white"
        >
          <X size={22} />
        </button>
        <video
          ref={videoRef}
          src="/codesync-demo.mp4"
          poster="/codesync-demo-poster.jpg"
          playsInline
          controls
          className="w-full rounded-xl border border-orange-300/40 shadow-2xl shadow-orange-500/30"
        />
      </div>
    </div>,
    document.body,
  )
}

const Hero = () => {
  const [demoOpen, setDemoOpen] = useState(false)

  return (
    <section className="relative z-10 mx-auto grid max-w-7xl items-center gap-12 px-6 pb-20 pt-10 lg:grid-cols-2">
      {/* left side */}
      <div>
        <span className="inline-block rounded-full border border-white/15 bg-white/5 px-4 py-1.5 text-xs text-orange-100">
          Real-time &nbsp;•&nbsp; Collaborative &nbsp;•&nbsp; Powerful
        </span>

        <h1 className="mt-6 text-5xl font-extrabold leading-tight text-white md:text-6xl">
          Code Together,
          <br />
          <span className="bg-gradient-to-r from-orange-300 to-blue-300 bg-clip-text text-transparent">
            Build Faster.
          </span>
        </h1>

        <p className="mt-6 max-w-md text-gray-300">
          CodeSync is a real-time collaborative code editor that lets you build,
          learn and create together — from anywhere, anytime.
        </p>

        <div className="mt-8 flex flex-wrap gap-4">
          <Link
            to="/login"
            className="flex items-center gap-2 rounded-lg bg-orange-400 px-6 py-3 font-medium text-white shadow-lg shadow-orange-400/30 hover:bg-orange-300"
          >
            <ArrowRight size={18} /> Get Started Free
          </Link>
          <button
            type="button"
            onClick={() => setDemoOpen(true)}
            className="flex items-center gap-2 rounded-lg border border-orange-300/60 px-6 py-3 text-white hover:bg-orange-300/10"
          >
            <Play size={16} /> Watch Demo
          </button>
        </div>

        <div className="mt-12 flex flex-wrap gap-8">
          {features.map(({ icon: Icon, title, sub }) => (
            <div key={title} className="flex items-center gap-3">
              <span className="rounded-lg bg-orange-300/15 p-2 text-orange-200">
                <Icon size={18} />
              </span>
              <p className="text-xs leading-tight text-gray-300">
                {title}
                <br />
                {sub}
              </p>
            </div>
          ))}
        </div>
      </div>

      {/* right side: preview image */}
      <div className="relative">
        <div className="absolute -inset-6 rounded-full bg-orange-400/30 blur-3xl" />
        <img
          src={editorPreview}
          alt="CodeSync editor preview showing collaborators editing main.py"
          className="relative w-full rounded-xl border border-white/10 shadow-2xl shadow-orange-500/40"
        />
      </div>

      {demoOpen && <DemoVideo onClose={() => setDemoOpen(false)} />}
    </section>
  )
}

export default Hero