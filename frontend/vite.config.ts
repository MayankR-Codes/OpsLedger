import { defineConfig } from 'vite'

// Vite serves the React entry point and forwards only API and documentation paths.
// A single browser origin preserves the server's Strict, HttpOnly session cookie.
const proxy = Object.fromEntries(['/api', '/health', '/docs', '/openapi.json']
  .map(path => [path, 'http://127.0.0.1:8000']))

export default defineConfig({
  server: { proxy, host: '127.0.0.1' },
  preview: { proxy, host: '127.0.0.1' },
})
