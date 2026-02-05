/** @type {import('next').NextConfig} */
const nextConfig = {
  // TypeScript build errors are now checked properly
  images: {
    // Enable image optimization for production (disable for dev if needed)
    unoptimized: process.env.NODE_ENV === 'development',
  },
}

export default nextConfig
