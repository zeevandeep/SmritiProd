#!/bin/bash

# Build script for iOS App Store deployment
set -e

echo "📱 Building Smriti for iOS App Store..."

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
npx cap sync ios

# Configure for production
echo "Configuring iOS for production..."

# Update server URL for production
if [ -n "$PRODUCTION_API_URL" ]; then
    sed -i.bak "s|\"url\": \"http://localhost:5000\"|\"url\": \"$PRODUCTION_API_URL\"|g" capacitor.config.json
fi

# Update bundle version
BUILD_NUMBER=$(date +%Y%m%d%H%M)
/usr/libexec/PlistBuddy -c "Set :CFBundleVersion $BUILD_NUMBER" ios/App/App/Info.plist

# Update marketing version if provided
if [ -n "$MARKETING_VERSION" ]; then
    /usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $MARKETING_VERSION" ios/App/App/Info.plist
fi

# Check for required certificates and provisioning profiles
echo "Checking iOS signing configuration..."
if [ ! -f "ios/App/App.xcodeproj/project.pbxproj" ]; then
    echo "❌ Error: iOS project not found"
    exit 1
fi

# Build for device (requires Xcode and proper signing)
if command -v xcodebuild &> /dev/null; then
    echo "Building iOS app..."
    cd ios/App
    
    # Clean build
    xcodebuild clean -project App.xcodeproj -scheme App
    
    # Archive for App Store
    xcodebuild archive \
        -project App.xcodeproj \
        -scheme App \
        -configuration Release \
        -archivePath "build/Smriti.xcarchive" \
        CODE_SIGN_STYLE=Manual \
        DEVELOPMENT_TEAM="$DEVELOPMENT_TEAM" \
        PROVISIONING_PROFILE_SPECIFIER="$PROVISIONING_PROFILE"
    
    # Export for App Store
    xcodebuild -exportArchive \
        -archivePath "build/Smriti.xcarchive" \
        -exportPath "build" \
        -exportOptionsPlist "../../scripts/ios-export-options.plist"
    
    cd ../..
    
    echo "✅ iOS build completed successfully!"
    echo "📱 Archive: ios/App/build/Smriti.xcarchive"
    echo "📦 IPA: ios/App/build/Smriti.ipa"
    echo "🍎 Ready for App Store submission"
else
    echo "⚠️  Xcode not available - iOS project prepared but not built"
    echo "📱 To complete build, run 'npx cap open ios' and build in Xcode"
fi

# Restore original config
if [ -f "capacitor.config.json.bak" ]; then
    mv capacitor.config.json.bak capacitor.config.json
fi

echo "📋 iOS build info:"
echo "  Bundle ID: com.smriti.app"
echo "  Version: $(cat ios/App/App/Info.plist | grep -A1 CFBundleShortVersionString | tail -1 | sed 's/.*>\(.*\)<.*/\1/')"
echo "  Build: $BUILD_NUMBER"