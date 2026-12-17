/** Keep the production output isolated and proxy API calls from the same host. */
const apiOrigin = process.env.DEALMIND_API_INTERNAL || 'http://127.0.0.1:8000/api';
const nextConfig = {
  distDir: '.next-build',
  async rewrites() {
    return [{ source: '/api/:path*', destination: `${apiOrigin}/:path*` }];
  },
};
export default nextConfig;
