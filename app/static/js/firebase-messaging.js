/**
 * Firebase Cloud Messaging Setup for Web Push Notifications
 * 
 * This module handles:
 * - Firebase initialization
 * - Notification permission requests
 * - FCM token registration with backend
 * - Foreground message handling
 */

// Firebase configuration - UPDATE THESE VALUES FROM FIREBASE CONSOLE
const firebaseConfig = {
  apiKey: "AIzaSyDjtJ6EY71les9FeS4MoiKVVCVTODJHMRo",
  authDomain: "smriti-f32d7.firebaseapp.com",
  projectId: "smriti-f32d7",
  storageBucket: "smriti-f32d7.appspot.com",
  messagingSenderId: "432644041725",
  appId: "1:432644041725:web:23a957c512dcdaeace0794"
};

// VAPID key for web push - Get this from Firebase Console > Project Settings > Cloud Messaging
const vapidKey = "BP9eCB1bLscnFGkjxC5gSHR4T4SxrfDeCmYBcG4QMbWhm_bpOoiegTRVFWgrCmIqeWVE5ePAS9TpqlszeD7dXTA";

class FirebaseNotificationManager {
    constructor() {
        this.messaging = null;
        this.currentToken = null;
        this.initialized = false;
    }

    /**
     * Initialize Firebase and request notification permission
     */
    async initialize() {
        try {
            // Check if Firebase config is set
            if (firebaseConfig.apiKey === "YOUR_API_KEY") {
                console.warn("⚠️ Firebase not configured. Push notifications disabled.");
                console.warn("Update firebaseConfig in firebase-messaging.js with your Firebase project settings.");
                return false;
            }

            // Check if service worker is supported
            if (!('serviceWorker' in navigator)) {
                console.warn("⚠️ Service Workers not supported. Push notifications disabled.");
                return false;
            }

            // Import Firebase SDKs dynamically
            const { initializeApp } = await import('https://www.gstatic.com/firebasejs/10.7.1/firebase-app.js');
            const { getMessaging, getToken, onMessage } = await import('https://www.gstatic.com/firebasejs/10.7.1/firebase-messaging.js');

            // Initialize Firebase
            const app = initializeApp(firebaseConfig);
            this.messaging = getMessaging(app);
            
            console.log("✅ Firebase initialized successfully");
            this.initialized = true;

            // Set up foreground message handler
            onMessage(this.messaging, (payload) => {
                console.log('📬 Foreground message received:', payload);
                this.handleForegroundMessage(payload);
            });

            return true;
        } catch (error) {
            console.error("❌ Firebase initialization failed:", error);
            return false;
        }
    }

    /**
     * Request notification permission and get FCM token
     */
    async requestPermissionAndGetToken() {
        if (!this.initialized) {
            const success = await this.initialize();
            if (!success) return null;
        }

        try {
            // Log current permission state BEFORE requesting
            console.log('🔔 Current permission state:', Notification.permission);
            
            // Request notification permission
            const permission = await Notification.requestPermission();
            console.log('🔔 Permission after request:', permission);
            
            if (permission !== 'granted') {
                console.log('❌ Notification permission denied');
                return null;
            }

            console.log('✅ Notification permission granted');

            // Get FCM token
            console.log('🔔 Importing getToken from Firebase...');
            const { getToken } = await import('https://www.gstatic.com/firebasejs/10.7.1/firebase-messaging.js');
            
            console.log('🔔 Registering service worker...');
            // Register service worker if not already registered
            let swRegistration = await navigator.serviceWorker.getRegistration('/static/sw.js');
            if (!swRegistration) {
                console.log('🔔 Service worker not found, registering...');
                swRegistration = await navigator.serviceWorker.register('/static/sw.js');
                console.log('✅ Service worker registered');
            } else {
                console.log('✅ Service worker already registered');
            }
            
            console.log('🔔 Waiting for service worker to activate...');
            
            // Add timeout for service worker ready
            const swReadyPromise = navigator.serviceWorker.ready;
            const timeoutPromise = new Promise((_, reject) => 
                setTimeout(() => reject(new Error('Service worker timeout after 10s')), 10000)
            );
            
            const swRegistration = await Promise.race([swReadyPromise, timeoutPromise])
                .catch(err => {
                    console.error('❌ Service worker ready failed:', err.message);
                    throw err;
                });
            console.log('🔔 Service worker ready:', swRegistration);
            
            console.log('🔔 Calling getToken with VAPID key:', vapidKey.substring(0, 20) + '...');
            const token = await getToken(this.messaging, { 
                vapidKey: vapidKey,
                serviceWorkerRegistration: swRegistration
            });

            if (token) {
                console.log('📱 FCM token obtained:', token.substring(0, 20) + '...');
                this.currentToken = token;
                return token;
            } else {
                console.log('❌ No registration token available');
                return null;
            }
        } catch (error) {
            console.error('❌ Error getting permission/token:', error);
            return null;
        }
    }

    /**
     * Register FCM token with backend
     */
    async registerTokenWithBackend(token) {
        try {
            const response = await fetch('/api/v1/notifications/register-token', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                credentials: 'include',
                body: JSON.stringify({
                    fcm_token: token,
                    device_type: 'web',
                    device_id: this.getDeviceId()
                })
            });

            if (response.ok) {
                const data = await response.json();
                console.log('✅ Token registered with backend:', data);
                localStorage.setItem('fcm_token_registered', 'true');
                return true;
            } else {
                const errorText = await response.text();
                console.error('❌ Failed to register token with backend:', {
                    status: response.status,
                    statusText: response.statusText,
                    error: errorText
                });
                return false;
            }
        } catch (error) {
            console.error('❌ Error registering token:', error);
            return false;
        }
    }

    /**
     * Get or create a unique device ID
     */
    getDeviceId() {
        let deviceId = localStorage.getItem('device_id');
        if (!deviceId) {
            deviceId = 'web_' + Math.random().toString(36).substring(2, 15);
            localStorage.setItem('device_id', deviceId);
        }
        return deviceId;
    }

    /**
     * Handle foreground messages (when app is open)
     */
    handleForegroundMessage(payload) {
        const { notification, data } = payload;
        
        // Show notification if we have permission
        if (Notification.permission === 'granted' && notification) {
            const notificationTitle = notification.title;
            const notificationOptions = {
                body: notification.body,
                icon: '/static/icon-192.png',
                badge: '/static/icon-192.png',
                data: data,
                tag: data?.type || 'general',
                requireInteraction: false
            };

            // Show notification
            navigator.serviceWorker.ready.then(registration => {
                registration.showNotification(notificationTitle, notificationOptions);
            });
        }
    }

    /**
     * Setup push notifications (call this after user logs in)
     */
    async setupPushNotifications() {
        try {
            // Clear old localStorage flag to force fresh setup
            localStorage.removeItem('fcm_token_registered');
            console.log('🔔 Starting fresh push notification setup');
            
            // Check if already registered
            const alreadyRegistered = localStorage.getItem('fcm_token_registered');
            if (alreadyRegistered && this.currentToken) {
                console.log('📱 Push notifications already set up');
                return true;
            }

            // Initialize Firebase
            const initialized = await this.initialize();
            if (!initialized) return false;

            // Get token
            const token = await this.requestPermissionAndGetToken();
            if (!token) return false;

            // Register with backend
            const registered = await this.registerTokenWithBackend(token);
            return registered;
        } catch (error) {
            console.error('❌ Error setting up push notifications:', error);
            return false;
        }
    }

    /**
     * Enable notifications (for settings page)
     * Returns {success: boolean, message: string}
     */
    async enableNotifications() {
        try {
            // Initialize Firebase
            const initialized = await this.initialize();
            if (!initialized) {
                return { success: false, message: 'Failed to initialize Firebase' };
            }

            // Get token (this will request permission)
            const token = await this.requestPermissionAndGetToken();
            if (!token) {
                return { success: false, message: 'Permission denied or failed to get token' };
            }

            // Register with backend
            const registered = await this.registerTokenWithBackend(token);
            if (!registered) {
                return { success: false, message: 'Failed to register token with server' };
            }

            return { success: true, message: 'Notifications enabled successfully' };
        } catch (error) {
            console.error('❌ Error enabling notifications:', error);
            return { success: false, message: error.message || 'Unknown error occurred' };
        }
    }

    /**
     * Deactivate push notifications
     */
    async deactivatePushNotifications() {
        if (!this.currentToken) return true;

        try {
            const response = await fetch(`/api/v1/notifications/deactivate-token?fcm_token=${this.currentToken}`, {
                method: 'DELETE',
                credentials: 'include'
            });

            if (response.ok) {
                console.log('✅ Token deactivated');
                localStorage.removeItem('fcm_token_registered');
                this.currentToken = null;
                return true;
            }
            return false;
        } catch (error) {
            console.error('❌ Error deactivating token:', error);
            return false;
        }
    }
}

// Create global instance
window.firebaseNotifications = new FirebaseNotificationManager();

// Auto-setup function
async function initializePushNotifications() {
    // Check if user is logged in (using server-provided auth status)
    const isAuthenticated = window.smritiAuth?.isAuthenticated || false;
    
    console.log('🔔 Firebase messaging script loaded, auth check:', isAuthenticated);
    
    if (isAuthenticated) {
        // Wait 2 seconds before prompting for notifications
        setTimeout(async () => {
            const success = await window.firebaseNotifications.setupPushNotifications();
            if (success) {
                console.log('✅ Push notifications enabled successfully');
            }
        }, 2000);
    } else {
        console.log('⚠️ User not authenticated, skipping push notification setup');
    }
}

// Run initialization - handle both cases: DOM already loaded or still loading
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initializePushNotifications);
} else {
    // DOM is already ready, run immediately
    initializePushNotifications();
}
