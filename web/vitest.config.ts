import { defineConfig } from 'vitest/config'

// The landing tests run hundreds of git commands; the limit is there to end a hang, not to judge speed.
export default defineConfig({ test: { testTimeout: 30000, include: ['test/**/*.test.ts'], allowOnly: false, retry: 0, environment: 'node' } })
