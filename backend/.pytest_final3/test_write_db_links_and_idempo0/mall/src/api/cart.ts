
import http from '@/utils/http'
export function fetchCart() { return http({ url: '/api/cart', method: 'GET' }) }
export function addItem() { return http({ url: `/api/cart/items`, method: 'POST' }) }
