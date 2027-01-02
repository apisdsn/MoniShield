// The number of new incidents: one request, one value for the sidebar and the Incidents page (lib/Sidebar.svelte polls it,
// the page sets it after a load or an action). The request does not count as activity of the session (api.peek).
import { writable } from 'svelte/store';
import { api } from '../api.js';

export const newIncidents = writable(0);
export async function refreshNew() {
  try { newIncidents.set((await api.peek('/api/v1/incidents/count')).new); } catch { /* the number stays; a 401 is handled by api.js */ }
}
/** Asks every minute while the tab is visible. -> stop(). */
export function watchNew() {
  const look = () => { if (!document.hidden) refreshNew(); };
  look();
  const id = setInterval(look, 60000);
  document.addEventListener('visibilitychange', look);
  return () => { clearInterval(id); document.removeEventListener('visibilitychange', look); };
}
