import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import {
  Aim,
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  Checked,
  CircleCheck,
  CircleClose,
  CirclePlus,
  Close,
  Connection,
  Cpu,
  DataAnalysis,
  DataBoard,
  Delete,
  Document,
  DocumentAdd,
  DocumentChecked,
  Download,
  EditPen,
  Files,
  Guide,
  Histogram,
  Location,
  Lock,
  MagicStick,
  Management,
  Menu,
  Message,
  Monitor,
  Odometer,
  OfficeBuilding,
  Plus,
  Promotion,
  Refresh,
  RefreshRight,
  Search,
  Share,
  TrendCharts,
  Upload,
  UploadFilled,
  User,
  View,
  Warning,
  WarningFilled,
} from '@element-plus/icons-vue'
import 'element-plus/dist/index.css'
import './assets/styles/global.css'
import App from './App.vue'
import router from './router'

const app = createApp(App)

const elementIcons = {
  Aim,
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  Checked,
  CircleCheck,
  CircleClose,
  CirclePlus,
  Close,
  Connection,
  Cpu,
  DataAnalysis,
  DataBoard,
  Delete,
  Document,
  DocumentAdd,
  DocumentChecked,
  Download,
  EditPen,
  Files,
  Guide,
  Histogram,
  Location,
  Lock,
  MagicStick,
  Management,
  Menu,
  Message,
  Monitor,
  Odometer,
  OfficeBuilding,
  Plus,
  Promotion,
  Refresh,
  RefreshRight,
  Search,
  Share,
  TrendCharts,
  Upload,
  UploadFilled,
  User,
  View,
  Warning,
  WarningFilled,
}

for (const [key, component] of Object.entries(elementIcons)) {
  app.component(key, component)
}

app.use(createPinia())
app.use(router)
app.use(ElementPlus)
app.mount('#app')
