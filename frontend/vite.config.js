import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const apiProxy = {
  target: process.env.VUEIO_API_PROXY || 'http://localhost:8000',
  changeOrigin: true
}

if (process.env.VUEIO_PROXY_INSECURE_COOKIES === '1') {
  apiProxy.configure = (proxy) => {
    proxy.on('proxyRes', (response) => {
      const cookies = response.headers['set-cookie']
      if (!cookies) return
      response.headers['set-cookie'] = (Array.isArray(cookies) ? cookies : [cookies])
        .map((cookie) => cookie.replace(/;\s*Secure(?=;|$)/gi, ''))
    })
  }
}

export default defineConfig({
  plugins: [vue()],
  server: {
    port: 3000,
    proxy: {
      '/api': apiProxy,
      // Sign in with Vue.io pages and discovery documents come from the engine.
      '/.well-known/oauth-': apiProxy,
      '/oauth/': apiProxy
    }
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    sourcemap: false,
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            {
              name: 'vue-vendor',
              test: /[\\/]node_modules[\\/](?:vue|@vue|vue-router)[\\/]/,
              priority: 20,
            },
            {
              name: 'app-shared',
              tags: ['$initial'],
              test: (id) => (
                !/[\\/]src[\\/]components[\\/]/.test(id)
                && !id.includes('.vue')
                && !id.endsWith('.css')
              ),
              minShareCount: 2,
              priority: 10,
            },
          ],
        },
      },
    },
  }
})
