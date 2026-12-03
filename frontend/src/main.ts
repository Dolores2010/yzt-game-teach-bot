import { createApp } from 'vue'
import App from './App.vue'
import pinia from './stores'
import router from './router'
import { vPermission } from './directives/permission'
import 'element-plus/theme-chalk/index.css'
import './styles/reset.scss'
import './styles/global.scss'
import './styles/transitions.scss'
import './styles/element-overrides.scss'

const app = createApp(App)
app.use(pinia)
app.use(router)
app.directive('permission', vPermission)
app.mount('#app')
