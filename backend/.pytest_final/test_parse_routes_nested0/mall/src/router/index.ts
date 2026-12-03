
import { createRouter } from 'vue-router'
const router = createRouter({
  routes: [
    { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue'),
      meta: { public: true, title: '登录' } },
    {
      path: '/',
      component: () => import('@/layouts/MallLayout.vue'),
      children: [
        { path: '', name: 'home', component: () => import('@/views/HomeView.vue'),
          meta: { title: '首页' } },
        { path: 'cart', name: 'cart', component: () => import('@/views/CartView.vue'),
          meta: { title: '购物车' } },
      ],
    },
  ],
})
