// Firebase Cloud Messaging Service Worker
// This file MUST be at the project root for FCM to work

importScripts("https://www.gstatic.com/firebasejs/10.7.1/firebase-app-compat.js");
importScripts("https://www.gstatic.com/firebasejs/10.7.1/firebase-messaging-compat.js");

// Initialize Firebase in the service worker
firebase.initializeApp({
  apiKey: "AIzaSyDjtJ6EY71les9FeS4MoiKVVCVTODJHMRo",
  authDomain: "smriti-f32d7.firebaseapp.com",
  projectId: "smriti-f32d7",
  storageBucket: "smriti-f32d7.appspot.com",
  messagingSenderId: "432644041725",
  appId: "1:432644041725:web:23a957c512dcdaeace0794"
});

const messaging = firebase.messaging();

// Handle background messages
messaging.onBackgroundMessage((payload) => {
  console.log('📬 Background message received:', payload);
  
  const notificationTitle = payload.notification?.title || 'Smriti';
  const notificationOptions = {
    body: payload.notification?.body || 'You have a new update',
    icon: '/static/icon-192.png',
    badge: '/static/icon-192.png',
    data: payload.data || {},
    tag: payload.data?.type || 'general',
    requireInteraction: false,
    vibrate: [200, 100, 200]
  };
  
  return self.registration.showNotification(notificationTitle, notificationOptions);
});

// Handle notification clicks
self.addEventListener('notificationclick', (event) => {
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
          if ('navigate' in client) {
            client.navigate(targetUrl);
          }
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
