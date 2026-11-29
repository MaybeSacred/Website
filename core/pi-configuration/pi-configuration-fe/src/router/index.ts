import { createRouter, createWebHistory } from 'vue-router'
import HomeView from '../views/HomeView.vue'

const router = createRouter({
  history: createWebHistory('/'),
  routes: [
    {
      path: '/pi-website/graphs',
      name: 'graphs',
      component: () => import('../views/GraphsView.vue'),
    },
    {
      path: '/pi-website/libraries',
      name: 'libraries',
      component: () => import('../views/LibrariesView.vue'),
    },
    {
      path: '/pi-website/',
      name: 'home',
      component: HomeView,
    },
  ],
})

export default router
