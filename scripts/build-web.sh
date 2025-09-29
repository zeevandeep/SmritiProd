#!/bin/bash

# Build script for web deployment
set -e

echo "🌐 Building Smriti for Web deployment..."

# Clean previous builds
echo "Cleaning previous builds..."
rm -rf dist/

# Install dependencies if needed
if [ ! -d "node_modules" ]; then
    echo "Installing dependencies..."
    npm install
fi

# Build the web application
echo "Building web application..."
mkdir -p dist

# Copy web assets from current structure
echo "Copying web assets..."

# Create directory structure
mkdir -p dist/js dist/css dist/static

# Copy main HTML file
if [ -f "build/index.html" ]; then
    cp build/index.html dist/
else
    echo "Creating index.html from template..."
    cat > dist/index.html << 'EOF'
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Smriti - AI Voice Journal</title>
    <link rel="manifest" href="manifest.json">
    <link rel="icon" type="image/png" href="static/icon-192.png">
    <meta name="theme-color" content="#4a5d6b">
    <meta name="apple-mobile-web-app-capable" content="yes">
    <meta name="apple-mobile-web-app-status-bar-style" content="default">
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; margin: 0; padding: 0; }
        .container { max-width: 600px; margin: 0 auto; padding: 20px; }
        .loading { text-align: center; margin-top: 50px; }
    </style>
</head>
<body>
    <div id="app">
        <div class="loading">Loading Smriti...</div>
    </div>
    <script src="js/platform-adapter.js"></script>
    <script src="js/smriti-app.js"></script>
    <script>
        if ('serviceWorker' in navigator) {
            navigator.serviceWorker.register('sw.js');
        }
    </script>
</body>
</html>
EOF
fi

# Copy JavaScript files
cp build/js/*.js dist/js/ 2>/dev/null || echo "Warning: No JS files found in build/js/"

# Copy CSS files if they exist
cp build/css/*.css dist/css/ 2>/dev/null || echo "No CSS files to copy"

# Copy static assets if they exist
cp -r static/* dist/static/ 2>/dev/null || echo "No static assets to copy"

echo "✅ Copied web assets to dist/"

# Update service worker cache version
CACHE_VERSION=$(date +%s)
if [ -f "dist/sw.js" ]; then
    sed -i.bak "s/const CACHE_NAME = 'smriti-v[0-9]*'/const CACHE_NAME = 'smriti-v$CACHE_VERSION'/" dist/sw.js
    rm -f dist/sw.js.bak
fi

# Update manifest with proper URLs
if [ -f "dist/manifest.json" ] && [ -n "$WEB_URL" ]; then
    sed -i.bak "s|\"start_url\": \"/\"|\"start_url\": \"$WEB_URL\"|g" dist/manifest.json
    rm -f dist/manifest.json.bak
fi

# Optimize assets for production
echo "Optimizing assets..."

# Minify JavaScript (if available)
if command -v uglifyjs &> /dev/null && [ -d "dist/js" ]; then
    for js_file in dist/js/*.js; do
        if [ -f "$js_file" ]; then
            echo "Minifying $(basename "$js_file")..."
            uglifyjs "$js_file" -o "${js_file%.js}.min.js"
            mv "${js_file%.js}.min.js" "$js_file"
        fi
    done
fi

# Create deployment info
echo "{
  \"version\": \"1.0.0\",
  \"build_date\": \"$(date -u +%Y-%m-%dT%H:%M:%SZ)\",
  \"platform\": \"web\",
  \"environment\": \"${ENVIRONMENT:-production}\",
  \"cache_version\": \"$CACHE_VERSION\"
}" > dist/build-info.json

echo "✅ Web build completed successfully!"
echo "📁 Build output: ./dist/"
echo "🚀 Ready for deployment to web servers"
echo ""
echo "Deployment commands:"
echo "  Production: rsync -avz dist/ user@server:/var/www/smriti/"
echo "  Testing: python -m http.server 8080 --directory dist"