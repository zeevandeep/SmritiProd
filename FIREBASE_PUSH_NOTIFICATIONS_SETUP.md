# Firebase Push Notifications Setup Guide

Complete guide to enable Firebase Cloud Messaging push notifications for Weekly Insights and Self-Care Nudges in Smriti.

## 👤 For Users: How to Enable Notifications

### What You'll Receive
- **Weekly Insights**: Every Sunday at 12 PM GMT, get a notification when your personalized weekly insights are ready
- **Self-Care Nudges**: Receive notifications when new self-care recommendations are generated based on your journal entries

### How to Enable Notifications

1. **Go to Settings**
   - Open the Smriti app
   - Tap the menu icon (☰) in the top right
   - Select "⚙️ Settings"

2. **Enable Push Notifications**
   - Scroll to the "Notifications" section
   - Click the "Enable Notifications" button
   - When prompted by your browser, click "Allow"

3. **Verify Status**
   - Once enabled, you'll see a green "Enabled" badge
   - The status text will confirm you'll receive notifications

### Troubleshooting

**"Notifications are blocked" message?**
If you see this message, your browser has blocked notifications. To fix:

1. Click the lock icon (🔒) in your browser's address bar
2. Find "Notifications" in the permissions list
3. Change it from "Block" to "Allow"
4. Refresh the page
5. Click "Enable Notifications" again

**On Android App:**
Notifications are automatically enabled when you install the app. Make sure to allow notification permissions when prompted.

---

## 📋 For Developers: Prerequisites

- ✅ Firebase project created (`smriti-f32d7`)
- ✅ Android app registered (`com.smriti.app`)
- ✅ `google-services.json` placed in `android/app/`

## 🔧 Backend Setup

### 1. Enable Cloud Messaging API

1. Go to [Firebase Console](https://console.firebase.google.com/)
2. Select your project (`smriti-f32d7`)
3. Navigate to **Project Settings** → **Cloud Messaging**
4. Click **Enable Cloud Messaging API** if not already enabled

### 2. Download Service Account Key

1. In Firebase Console, go to **Project Settings** → **Service Accounts**
2. Click **Generate New Private Key**
3. Download the JSON file
4. **Set as environment variable:**

```bash
# Option 1: Set as environment variable (recommended for Replit)
# Copy the entire JSON content and set it as FIREBASE_SERVICE_ACCOUNT

# Option 2: Save file as firebase-service-account.json in project root (not recommended for security)
```

### 3. Set Firebase Service Account Secret

In Replit Secrets (Tools → Secrets), add:

**Key:** `FIREBASE_SERVICE_ACCOUNT`

**Value:** Paste the entire JSON content from the service account file

Example:
```json
{
  "type": "service_account",
  "project_id": "smriti-f32d7",
  "private_key_id": "...",
  "private_key": "-----BEGIN PRIVATE KEY-----\n...\n-----END PRIVATE KEY-----\n",
  "client_email": "firebase-adminsdk-...@smriti-f32d7.iam.gserviceaccount.com",
  "client_id": "...",
  "auth_uri": "https://accounts.google.com/o/oauth2/auth",
  "token_uri": "https://oauth2.googleapis.com/token",
  "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
  "client_x509_cert_url": "..."
}
```

## 🌐 Web Frontend Setup

### 1. Get Firebase Web App Configuration

1. In Firebase Console, go to **Project Settings** → **General**
2. Scroll to **Your apps** section
3. If no web app exists, click **Add app** → **Web**
4. Copy the Firebase configuration object

### 2. Get VAPID Key for Web Push

1. In Firebase Console, go to **Project Settings** → **Cloud Messaging**
2. Scroll to **Web Push certificates**
3. Click **Generate key pair** if none exists
4. Copy the **Key pair** value

### 3. Update Firebase Configuration in Frontend

Edit `app/static/js/firebase-messaging.js`:

```javascript
// Line 9-15: Update with your Firebase config
const firebaseConfig = {
    apiKey: "YOUR_API_KEY",                    // From Firebase Console
    authDomain: "smriti-f32d7.firebaseapp.com",
    projectId: "smriti-f32d7",
    storageBucket: "smriti-f32d7.firebasestorage.app",
    messagingSenderId: "YOUR_SENDER_ID",       // From Firebase Console
    appId: "YOUR_APP_ID"                       // From Firebase Console
};

// Line 18: Update with your VAPID key
const vapidKey = "YOUR_VAPID_KEY";            // From Cloud Messaging → Web Push certificates
```

### 4. Add Firebase Script to HTML Templates

Add this script tag **before** the closing `</body>` tag in these templates:

- `app/templates/reflect.html`
- `app/templates/insights.html`
- `app/templates/self-care-nudges.html`
- `app/templates/settings.html`
- Any other authenticated pages

```html
<!-- Firebase Cloud Messaging -->
<script src="/static/js/firebase-messaging.js"></script>
```

**Example placement:**
```html
    <!-- Other scripts -->
    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0-alpha1/dist/js/bootstrap.bundle.min.js"></script>
    <script src="/static/js/secureFetch.js"></script>
    
    <!-- Firebase Cloud Messaging -->
    <script src="/static/js/firebase-messaging.js"></script>
</body>
</html>
```

## 📱 Database Migration

The database tables are created automatically when the app starts. To manually verify:

```bash
# Check if user_fcm_tokens table was created
psql $DATABASE_URL -c "SELECT * FROM user_fcm_tokens LIMIT 1;"
```

**Table Schema:**
- `id` (UUID) - Primary key
- `user_id` (UUID) - Foreign key to users table
- `fcm_token` (TEXT) - Firebase Cloud Messaging token
- `device_type` (VARCHAR) - 'android', 'ios', or 'web'
- `device_id` (VARCHAR) - Device identifier
- `is_active` (BOOLEAN) - Active status
- `created_at` (TIMESTAMP) - Creation timestamp
- `updated_at` (TIMESTAMP) - Update timestamp

## 🧪 Testing

### 1. Test Backend Notification Service

```bash
# Check if Firebase Admin SDK initializes
python -c "from app.services.notification_service import NotificationService; from app.db.database import SessionLocal; db = SessionLocal(); ns = NotificationService(db); print('✅ Firebase initialized' if ns else '❌ Failed')"
```

### 2. Test Frontend Token Registration

1. Open browser DevTools (F12)
2. Go to the authenticated app page
3. Check console logs for:
   - `✅ Firebase initialized successfully`
   - `✅ Notification permission granted`
   - `📱 FCM token obtained: ...`
   - `✅ Token registered with backend`

### 3. Test End-to-End Notification Flow

**Option 1: Use Test Endpoint**
```bash
# Get your user ID from the database
USER_ID="your-user-id-here"

# Send test notification (requires authentication)
curl -X GET "http://localhost:5000/api/v1/notifications/test/${USER_ID}?notification_type=weekly_insight" \
  -H "Cookie: refresh_token=YOUR_TOKEN" \
  -H "Content-Type: application/json"
```

**Option 2: Manually Trigger Insights/Nudges**
```bash
# Trigger weekly insights generation
curl -X POST "http://localhost:5000/api/v1/weekly-insights/generate/${USER_ID}" \
  -H "Cookie: refresh_token=YOUR_TOKEN" \
  -H "Content-Type: application/json"

# Trigger self-care nudges generation
curl -X POST "http://localhost:5000/api/v1/self-care-nudges/generate/${USER_ID}" \
  -H "Cookie: refresh_token=YOUR_TOKEN" \
  -H "Content-Type: application/json"
```

### 4. Verify Notification Delivery

**Web:**
- Browser should show notification permission prompt
- Notification should appear in browser notifications
- Clicking notification should navigate to correct page

**Android:**
- Notification should appear in Android notification tray
- Tapping notification should open the app

## 📊 Notification Behavior

### Weekly Insights
- **Trigger:** Every Sunday at 12 PM GMT (via cron job)
- **Condition:** User has ≥2 memory anchors in the past week
- **Title:** "🌟 Your Weekly Insight is Ready"
- **Body:** "Discover patterns and reflections from your week"
- **Click Action:** Navigate to `/insights/{insight_id}`

### Self-Care Nudges
- **Trigger:** Weekly based on memory anchor data
- **Condition:** User has ≥2 memory anchors in the 7-day period
- **Title:** "💙 New Self-Care Suggestions"
- **Body:** "Personalized nudges based on your journey this week"
- **Click Action:** Navigate to `/self-care/{nudge_id}`

## 🛠️ Troubleshooting

### Backend Issues

**Problem:** `Firebase not initialized` warning
- **Solution:** Verify `FIREBASE_SERVICE_ACCOUNT` secret is set correctly
- Check logs: `grep -i "firebase" /tmp/logs/*.log`

**Problem:** Notifications not sending
- **Solution:** Check user has registered FCM tokens
  ```sql
  SELECT * FROM user_fcm_tokens WHERE user_id = 'YOUR_USER_ID';
  ```

### Frontend Issues

**Problem:** `Firebase not configured` warning
- **Solution:** Update `firebaseConfig` and `vapidKey` in `firebase-messaging.js`

**Problem:** Permission denied
- **Solution:** User must grant notification permission in browser

**Problem:** No token received
- **Solution:** 
  - Check service worker is registered: `navigator.serviceWorker.ready`
  - Verify VAPID key is correct
  - Check browser console for errors

## 🔐 Security Notes

1. **Never commit** `firebase-service-account.json` to git
2. **Never expose** the service account key in frontend code
3. **Use environment variables** for backend credentials
4. **Firebase web config** is safe to include in frontend (it's public)
5. **VAPID keys** are public and safe to include in frontend

## 📝 API Endpoints

### Register FCM Token
```
POST /api/v1/notifications/register-token
Body: {
  "fcm_token": "string",
  "device_type": "web|android|ios",
  "device_id": "string" (optional)
}
```

### Deactivate FCM Token
```
DELETE /api/v1/notifications/deactivate-token?fcm_token=TOKEN
```

### Test Notification (Dev Only)
```
GET /api/v1/notifications/test/{user_id}?notification_type=weekly_insight|self_care_nudge
```

## ✅ Checklist

- [ ] Cloud Messaging API enabled in Firebase Console
- [ ] Service account key downloaded and set as `FIREBASE_SERVICE_ACCOUNT` secret
- [ ] Firebase web config updated in `firebase-messaging.js`
- [ ] VAPID key updated in `firebase-messaging.js`
- [ ] Firebase script added to HTML templates
- [ ] Database table `user_fcm_tokens` created (automatic)
- [ ] Test notification sent successfully
- [ ] Notification click navigation works correctly

## 📚 Additional Resources

- [Firebase Cloud Messaging Documentation](https://firebase.google.com/docs/cloud-messaging)
- [FCM Server Setup](https://firebase.google.com/docs/cloud-messaging/server)
- [Web Push Protocol](https://firebase.google.com/docs/cloud-messaging/js/client)

---

**Need help?** Check the logs or contact support.
