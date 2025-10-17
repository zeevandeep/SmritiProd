const CACHE_NAME = 'smriti-v4-new-logo-oct-2025';
const urlsToCache = [
  '/',
  '/journal',
  '/entries',
  '/reflections',
  '/static/manifest.json',
  '/static/icon-192.png',
  '/static/icon-512.png',
  '/static/apple-touch-icon.png',
  '/static/favicon.ico',
  'https://cdn.jsdelivr.net/npm/bootstrap@5.3.0-alpha1/dist/css/bootstrap.min.css',
  'https://cdn.jsdelivr.net/npm/bootstrap@5.3.0-alpha1/dist/js/bootstrap.bundle.min.js',
  'https://cdn.jsdelivr.net/npm/bootstrap-icons@1.7.2/font/bootstrap-icons.css'
];

// Install service worker and skip waiting to activate immediately
self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(cache => {
        console.log('Opened cache:', CACHE_NAME);
        return cache.addAll(urlsToCache);
      })
      .then(() => self.skipWaiting())
  );
});

// Fetch event - serve from cache when offline
self.addEventListener('fetch', event => {
  event.respondWith(
    caches.match(event.request)
      .then(response => {
        // Return cached version or fetch from network
        if (response) {
          return response;
        }
        return fetch(event.request);
      }
    )
  );
});

// Activate service worker and clear old caches
self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(cacheNames => {
      // Delete old caches but keep the current one
      return Promise.all(
        cacheNames.map(cacheName => {
          if (cacheName !== CACHE_NAME) {
            console.log('Deleting old cache:', cacheName);
            return caches.delete(cacheName);
          }
        })
      );
    }).then(() => {
      // Force clients to use the new service worker immediately
      return self.clients.claim();
    })
  );
});

// Firebase Cloud Messaging - Background message handler
self.addEventListener('push', event => {
  console.log('📬 Push notification received:', event);
  
  let notificationData = {};
  
  try {
    if (event.data) {
      notificationData = event.data.json();
    }
  } catch (e) {
    console.error('Failed to parse push data:', e);
  }
  
  const title = notificationData.notification?.title || 'Smriti';
  const options = {
    body: notificationData.notification?.body || 'You have a new update',
    icon: '/static/icon-192.png',
    badge: '/static/icon-192.png',
    data: notificationData.data || {},
    tag: notificationData.data?.type || 'general',
    requireInteraction: false,
    vibrate: [200, 100, 200]
  };
  
  event.waitUntil(
    self.registration.showNotification(title, options)
  );
});

// Handle notification clicks
self.addEventListener('notificationclick', event => {
  console.log('🔔 Notification clicked:', event.notification.data);
  
  event.notification.close();
  
  const data = event.notification.data;
  let targetUrl = '/';
  
  // Determine where to navigate based on notification type
  if (data.type === 'weekly_insight' && data.insight_id) {
    targetUrl = `/insights#${data.insight_id}`;
  } else if (data.type === 'self_care_nudge' && data.nudge_id) {
    targetUrl = `/self-care#${data.nudge_id}`;
  } else if (data.click_action) {
    targetUrl = data.click_action;
  }
  
  // Open or focus the app window
  event.waitUntil(
    clients.matchAll({ type: 'window', includeUncontrolled: true }).then(clientList => {
      // If a window is already open, focus it and navigate
      for (const client of clientList) {
        if ('focus' in client) {
          client.focus();
          client.navigate(targetUrl);
          return;
        }
      }
      // Otherwise, open a new window
      if (clients.openWindow) {
        return clients.openWindow(targetUrl);
      }
    })
  );
});