# Smriti Build Pipeline

This document describes how to build and deploy Smriti across all platforms.

## Prerequisites

### For Web Deployment
- Node.js 18+ and npm
- Web server or hosting platform

### For iOS Deployment
- macOS with Xcode 14+
- iOS Developer Account
- Valid signing certificates and provisioning profiles
- Set environment variables:
  - `DEVELOPMENT_TEAM`: Your Apple Developer Team ID
  - `PROVISIONING_PROFILE`: Your provisioning profile name

### For Android Deployment
- Android SDK and tools
- Java Development Kit (JDK) 11+
- Android signing keystore for Play Store
- Set environment variables:
  - `ANDROID_HOME`: Path to Android SDK
  - `KEYSTORE_PASSWORD`: Keystore password
  - `KEY_ALIAS`: Key alias name
  - `KEY_PASSWORD`: Key password

## Quick Start

### Build All Platforms
```bash
./scripts/deploy.sh all production
```

### Build Individual Platforms
```bash
# Web only
./scripts/build-web.sh

# iOS only
./scripts/build-ios.sh

# Android only
./scripts/build-android.sh
```

## Detailed Build Process

### 1. Web Build
Builds a production-ready PWA:
```bash
./scripts/build-web.sh
```

**Output**: `build/` directory with optimized web assets
**Features**:
- Minified JavaScript
- Updated service worker with cache versioning
- Production manifest.json
- Build metadata

### 2. iOS Build
Prepares and builds iOS app for App Store:
```bash
./scripts/build-ios.sh
```

**Requirements**:
- Set `PRODUCTION_API_URL` environment variable
- Configure signing in Xcode
- Valid provisioning profiles

**Output**: 
- `ios/App/build/Smriti.xcarchive`
- `ios/App/build/Smriti.ipa` (if fully configured)

### 3. Android Build
Prepares and builds Android app for Play Store:
```bash
./scripts/build-android.sh
```

**Requirements**:
- Android SDK installed
- Signing keystore configured
- Set environment variables for signing

**Output**:
- `android/app/build/outputs/apk/debug/app-debug.apk` (debug)
- `android/app/build/outputs/bundle/release/app-release.aab` (release)

## Environment Configuration

### Development
```bash
export ENVIRONMENT=development
export API_URL=http://localhost:5000
```

### Production
```bash
export ENVIRONMENT=production
export PRODUCTION_API_URL=https://your-api-domain.com
export MARKETING_VERSION=1.0.0
```

### iOS Signing
```bash
export DEVELOPMENT_TEAM=YOUR_TEAM_ID
export PROVISIONING_PROFILE=YOUR_PROFILE_NAME
```

### Android Signing
```bash
export ANDROID_HOME=/path/to/android-sdk
export KEYSTORE_PASSWORD=your_keystore_password
export KEY_ALIAS=your_key_alias
export KEY_PASSWORD=your_key_password
```

## App Store Submission

### iOS App Store
1. Build with production configuration
2. Archive appears in Xcode Organizer
3. Submit through Organizer or use command line:
   ```bash
   xcrun altool --upload-app -f ios/App/build/Smriti.ipa \
     --username YOUR_APPLE_ID --password YOUR_APP_PASSWORD
   ```

### Google Play Store
1. Build release AAB with signing
2. Upload to Google Play Console:
   - Go to Play Console > Your App > Release Management
   - Upload `android/app/build/outputs/bundle/release/app-release.aab`
   - Follow Play Store submission process

## Continuous Integration

The build scripts are designed to work with CI/CD platforms:

### GitHub Actions Example
```yaml
name: Build and Deploy
on: [push]
jobs:
  build:
    runs-on: macos-latest
    steps:
      - uses: actions/checkout@v3
      - name: Setup Node.js
        uses: actions/setup-node@v3
        with:
          node-version: '18'
      - name: Build all platforms
        run: ./scripts/deploy.sh all production
        env:
          PRODUCTION_API_URL: ${{ secrets.PRODUCTION_API_URL }}
          DEVELOPMENT_TEAM: ${{ secrets.DEVELOPMENT_TEAM }}
```

## Troubleshooting

### Common Issues

1. **iOS Build Fails**: Check signing configuration and provisioning profiles
2. **Android Build Fails**: Verify Android SDK path and signing keystore
3. **Web Assets Missing**: Ensure `build-web.sh` runs successfully first
4. **Permission Errors**: Run `chmod +x scripts/*.sh` to make scripts executable

### Build Verification

After building, verify outputs:
```bash
# Check web build
ls -la build/

# Check iOS build
ls -la ios/App/build/

# Check Android build
ls -la android/app/build/outputs/
```

## Version Management

- **Web**: Version in `build-info.json`
- **iOS**: CFBundleVersion and CFBundleShortVersionString in Info.plist
- **Android**: versionCode and versionName in build.gradle

Versions are automatically incremented during builds using timestamp-based versioning.