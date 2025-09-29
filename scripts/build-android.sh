#!/bin/bash

# Build script for Android Play Store deployment
set -e

echo "🤖 Building Smriti for Android Play Store..."

# Check prerequisites
if ! command -v npx &> /dev/null; then
    echo "❌ Error: npm/npx is required"
    exit 1
fi

# Build web assets first
echo "Building web assets..."
./scripts/build-web.sh

# Sync with Capacitor
echo "Syncing with Capacitor..."
npx cap sync android

# Configure for production
echo "Configuring Android for production..."

# Update server URL for production
if [ -n "$PRODUCTION_API_URL" ]; then
    sed -i.bak "s|\"url\": \"http://localhost:5000\"|\"url\": \"$PRODUCTION_API_URL\"|g" capacitor.config.json
fi

# Update version code and name
VERSION_CODE=$(date +%Y%m%d%H)
if [ -n "$VERSION_NAME" ]; then
    sed -i.bak "s/versionName \"[^\"]*\"/versionName \"$VERSION_NAME\"/" android/app/build.gradle
fi
sed -i.bak "s/versionCode [0-9]*/versionCode $VERSION_CODE/" android/app/build.gradle

# Check for Android SDK
if [ -z "$ANDROID_HOME" ]; then
    echo "⚠️  ANDROID_HOME not set - checking for common locations..."
    for path in "$HOME/Android/Sdk" "/opt/android-sdk" "/usr/lib/android-sdk"; do
        if [ -d "$path" ]; then
            export ANDROID_HOME="$path"
            export PATH="$PATH:$ANDROID_HOME/tools:$ANDROID_HOME/platform-tools"
            echo "✅ Found Android SDK at $ANDROID_HOME"
            break
        fi
    done
fi

# Build Android app
if [ -n "$ANDROID_HOME" ] && [ -f "$ANDROID_HOME/tools/bin/sdkmanager" ]; then
    echo "Building Android app..."
    cd android
    
    # Clean build
    ./gradlew clean
    
    # Build debug APK for testing
    echo "Building debug APK..."
    ./gradlew assembleDebug
    
    # Build release AAB for Play Store (requires signing configuration)
    if [ -f "app/release-keystore.jks" ] && [ -n "$KEYSTORE_PASSWORD" ]; then
        echo "Building release AAB..."
        ./gradlew bundleRelease \
            -Pandroid.injected.signing.store.file=app/release-keystore.jks \
            -Pandroid.injected.signing.store.password="$KEYSTORE_PASSWORD" \
            -Pandroid.injected.signing.key.alias="$KEY_ALIAS" \
            -Pandroid.injected.signing.key.password="$KEY_PASSWORD"
        
        echo "✅ Android AAB built successfully!"
        echo "📦 AAB: android/app/build/outputs/bundle/release/app-release.aab"
        echo "🏪 Ready for Play Store submission"
    else
        echo "⚠️  Release keystore not configured - only debug build available"
        echo "📦 Debug APK: android/app/build/outputs/apk/debug/app-debug.apk"
        echo "ℹ️  To build release version, configure signing in android/app/build.gradle"
    fi
    
    cd ..
else
    echo "⚠️  Android SDK not available - Android project prepared but not built"
    echo "🔧 To complete build, install Android SDK and run 'npx cap open android'"
fi

# Restore original config
if [ -f "capacitor.config.json.bak" ]; then
    mv capacitor.config.json.bak capacitor.config.json
fi

echo "📋 Android build info:"
echo "  Package: com.smriti.app"
echo "  Version: $(grep versionName android/app/build.gradle | sed 's/.*"\(.*\)".*/\1/')"
echo "  Version Code: $VERSION_CODE"