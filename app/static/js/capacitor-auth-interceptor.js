// Capacitor Auth Interceptor
// Intercepts all HTTP requests and adds auth tokens from Preferences as cookies

(function() {
    if (!window.Capacitor || !window.Capacitor.isNativePlatform()) {
        console.log('Not a native platform, skipping auth interceptor');
        return;
    }

    console.log('🔐 Initializing Capacitor Auth Interceptor...');

    // Store original fetch
    const originalFetch = window.fetch;

    // Override fetch to include tokens as cookies
    window.fetch = async function(...args) {
        const url = args[0];
        
        // Skip interceptor for auth endpoints (they create the tokens)
        if (typeof url === 'string' && url.includes('/api/v1/auth/')) {
            console.log('🔓 Auth endpoint detected, skipping interceptor:', url);
            return originalFetch.apply(this, args);
        }
        
        try {
            const { Preferences } = window.Capacitor.Plugins;
            
            // Get stored tokens
            const accessTokenObj = await Preferences.get({ key: 'smriti_access_token' });
            const refreshTokenObj = await Preferences.get({ key: 'smriti_refresh_token' });
            
            const accessToken = accessTokenObj.value;
            const refreshToken = refreshTokenObj.value;

            if (accessToken || refreshToken) {
                // Get the Request object
                let request = args[0];
                let options = args[1] || {};
                
                // Build Cookie header
                let cookies = [];
                if (accessToken) cookies.push(`smriti_access_token=${accessToken}`);
                if (refreshToken) cookies.push(`smriti_refresh_token=${refreshToken}`);
                
                // Merge headers
                const headers = new Headers(options.headers || {});
                if (cookies.length > 0) {
                    const existingCookie = headers.get('Cookie');
                    const cookieValue = existingCookie 
                        ? `${existingCookie}; ${cookies.join('; ')}` 
                        : cookies.join('; ');
                    headers.set('Cookie', cookieValue);
                }
                
                // Update options with new headers
                options.headers = headers;
                args[1] = options;
            }
        } catch (e) {
            console.error('Error in auth interceptor:', e);
        }
        
        // Call original fetch
        return originalFetch.apply(this, args);
    };

    console.log('✅ Capacitor Auth Interceptor initialized');
})();
