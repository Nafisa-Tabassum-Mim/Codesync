import { Link } from 'react-router-dom'

// Shown for any address that does not exist, instead of the router's error screen
const NotFound = () => (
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

export default NotFound
