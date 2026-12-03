import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import { resolve } from 'path'

import AutoImport from 'unplugin-auto-import/vite'
import Components from 'unplugin-vue-components/vite'
import { ElementPlusResolver } from 'unplugin-vue-components/resolvers'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')

  return {
    plugins: [
      vue(),
      AutoImport({
        resolvers: [ElementPlusResolver()],
        dts: 'src/auto-imports.d.ts',
      }),
      Components({
        resolvers: [ElementPlusResolver()],
        dts: 'src/components.d.ts',
      }),
    ],
    resolve: {
      alias: {
        '@': resolve(__dirname, 'src'),
      },
    },
    css: {
      preprocessorOptions: {
        scss: {
          additionalData: `@use "sass:color";\n@use "@/styles/variables" as *;\n@use "@/styles/mixins" as *;`,
        },
      },
    },
    server: {
      allowedHosts: ['yuanagent.neusoft.edu.cn'],
      proxy: {
        '/api': {
          // 后端路由本身带 /api 前缀，故不做 rewrite，直接透传
          // 用 127.0.0.1 而非 localhost：避免 Windows 下 Node 优先解析 IPv6(::1) 导致代理 502
          target: env.VITE_PROXY_TARGET || 'http://127.0.0.1:8000',
          changeOrigin: true,
        },
      },
    },
  }
})
