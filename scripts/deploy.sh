#!/bin/bash

# Main deployment script for all platforms
set -e

PLATFORM=${1:-"all"}
ENVIRONMENT=${2:-"production"}

echo "🚀 Smriti Deployment Script"
echo "Platform: $PLATFORM"
echo "Environment: $ENVIRONMENT"
echo "=================================="

# Load environment variables if available
if [ -f ".env.$ENVIRONMENT" ]; then
    echo "Loading environment: .env.$ENVIRONMENT"
    export $(cat .env.$ENVIRONMENT | xargs)
fi

# Make scripts executable
chmod +x scripts/*.sh

case $PLATFORM in
    "web")
        echo "🌐 Deploying web version..."
        ./scripts/build-web.sh
        
        # Deploy to hosting platform (example commands)
        if [ "$ENVIRONMENT" = "production" ]; then
            echo "Deploying to production web server..."
            # rsync -avz build/ user@server:/var/www/smriti/
            # Or use your preferred deployment method
        fi
        ;;
        
    "ios")
        echo "📱 Deploying iOS version..."
        ./scripts/build-ios.sh
        
        if [ "$ENVIRONMENT" = "production" ]; then
            echo "Ready for App Store submission!"
            echo "Next steps:"
            echo "1. Open ios/App/build/Smriti.xcarchive in Xcode"
            echo "2. Use Organizer to submit to App Store"
            echo "3. Or use: xcrun altool --upload-app -f ios/App/build/Smriti.ipa"
        fi
        ;;
        
    "android")
        echo "🤖 Deploying Android version..."
        ./scripts/build-android.sh
        
        if [ "$ENVIRONMENT" = "production" ]; then
            echo "Ready for Play Store submission!"
            echo "Next steps:"
            echo "1. Upload android/app/build/outputs/bundle/release/app-release.aab"
            echo "2. Submit through Google Play Console"
        fi
        ;;
        
    "all")
        echo "🌟 Building all platforms..."
        ./scripts/build-web.sh
        ./scripts/build-ios.sh
        ./scripts/build-android.sh
        
        echo ""
        echo "✅ All builds completed!"
        echo "📦 Web: build/"
        echo "📱 iOS: ios/App/build/"
        echo "🤖 Android: android/app/build/outputs/"
        ;;
        
    *)
        echo "❌ Unknown platform: $PLATFORM"
        echo "Usage: $0 [web|ios|android|all] [development|production]"
        exit 1
        ;;
esac

echo ""
echo "🎉 Deployment completed successfully!"
echo "Timestamp: $(date)"