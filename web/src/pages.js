// The pages of the app, each a file of its own that is loaded when first needed (stage 66; lib/Lazy.svelte). The shell
// (sidebar, header, routing) is the only part of the first download.
import { registry } from './lib/lazy.js';

export const pages = registry({
  'login': () => import('./pages/Login.svelte'),
  'landing': () => import('./pages/Landing.svelte'),
  'change-password': () => import('./pages/ChangePassword.svelte'),
  'account-email': () => import('./pages/AccountEmail.svelte'),
  'config': () => import('./pages/AdminConfig.svelte'),
  'configuration': () => import('./pages/Configuration.svelte'),
  'services': () => import('./pages/Services.svelte'),
  'log-formats': () => import('./pages/LogFormats.svelte'),
  'analysis-settings': () => import('./pages/AnalysisSettings.svelte'),
  'containers': () => import('./pages/Containers.svelte'),
  'pods': () => import('./pages/Pods.svelte'),
  'business': () => import('./pages/Business.svelte'),
  'tracing': () => import('./pages/Tracing.svelte'),
  'raw-logs': () => import('./pages/RawLogs.svelte'),
  'command-center': () => import('./pages/CommandCenter.svelte'),
  'ip': () => import('./pages/IpProfile.svelte'),
  'admin-users': () => import('./pages/AdminUsers.svelte'),
  'admin-ingest': () => import('./pages/AdminIngest.svelte'),
  'collectors': () => import('./pages/Collectors.svelte'),
  'incidents': () => import('./pages/Incidents.svelte'),
  'servers': () => import('./pages/Servers.svelte'),
  'endpoints': () => import('./pages/Endpoints.svelte'),
  'overview': () => import('./pages/Overview.svelte'),
  'service': () => import('./pages/Service.svelte'),
  'trends': () => import('./pages/Trends.svelte'),
  'security': () => import('./pages/Security.svelte'),
  'root-causes': () => import('./pages/RootCause.svelte'),
  'availability': () => import('./pages/Availability.svelte'),
});

// what a user is likely to open next: fetched when the browser has nothing else to do
const NEXT = ['overview', 'command-center', 'security', 'trends', 'root-causes', 'raw-logs', 'service', 'ip'];

export function preloadPages() {
  const idle = window.requestIdleCallback ?? ((f) => setTimeout(f, 1500));
  const queue = [...NEXT];
  const next = () => { const name = queue.shift(); if (name) pages.load(name).then(() => idle(next), () => {}); };   // a failure is handled when the page is opened
  idle(next);
}
