// Shared application state (kept in its own module so pages can import it without cycles).
import { api } from './api.js';

export const state = { user: null, meta: null, company: 'Garment Flow' };
export const can = {
  write: () => ['admin', 'planner'].includes(state.user?.role),
  admin: () => state.user?.role === 'admin',
};
export async function getMeta(force = false) {
  if (!state.meta || force) state.meta = await api.get('/meta');
  return state.meta;
}
export const invalidateMeta = () => { state.meta = null; };
export const navigate = (hash) => { location.hash = hash; };
