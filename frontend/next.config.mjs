/** @type {import('next').NextConfig} */
const nextConfig = {
  allowedDevOrigins: ["http://127.0.0.1:3000", "http://localhost:3000"],
  // TypeScript build errors are now checked properly
  images: {
    // Enable image optimization for production (disable for dev if needed)
    unoptimized: process.env.NODE_ENV === 'development',
  },
}

export default nextConfig
