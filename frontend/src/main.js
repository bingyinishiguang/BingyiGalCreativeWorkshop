import { createApp }from 'vue'
import { createPinia }from 'pinia'
import router from './router/index.js'
import App from './App.vue'
import './styles/lxgw-wenkai.css'
import './styles/tokens.css'
import './styles/components.css'

createApp(App).use(createPinia()).use(router).mount('#app')
