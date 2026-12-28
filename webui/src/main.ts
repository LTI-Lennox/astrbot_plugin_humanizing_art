import { createApp } from 'vue'
import App from './App.vue'
import './style.css'
import { release } from './release'

document.title = '活人术 · v' + release.version + ' · 更新于 ' + release.updated

createApp(App).mount('#app')
