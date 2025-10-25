// Minimal service worker for FCM only - no caching
console.log('🔔 Service worker installing...');

// Install immediately
self.addEventListener('install', event => {
  console.log('🔔 Service worker installed');
  self.skipWaiting();
});

// Activate immediately
self.addEventListener('activate', event => {
  console.log('🔔 Service worker activated');
  event.waitUntil(self.clients.claim());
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
