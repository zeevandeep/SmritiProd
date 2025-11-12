/**
 * Capacitor Integration for Native Smriti App
 * Enhances the existing web app with native functionality
 */

console.log("🚀 Capacitor App Script Loading...");

class SmritiNativeApp {
    constructor() {
        this.isReady = false;
        this.init();
    }
    
    async init() {
        console.log('Initializing Smriti Native App...');
        
        // Wait for platform adapter
        if (!window.platformAdapter) {
            await this.waitForPlatformAdapter();
        }
        
        await this.setupNativeFeatures();
        this.isReady = true;
        
        console.log('Smriti Native App ready!');
        this.dispatchEvent('smriti:native:ready');
    }
    
    async waitForPlatformAdapter() {
        return new Promise((resolve) => {
            const checkAdapter = () => {
                if (window.platformAdapter) {
                    resolve();
                } else {
                    setTimeout(checkAdapter, 100);
                }
            };
            checkAdapter();
        });
    }
    
    async setupNativeFeatures() {
        const adapter = window.platformAdapter;
        
        // Configure status bar for native apps
        if (adapter.isNative) {
            await adapter.configureStatusBar({
                backgroundColor: '#4a5d6b',
                style: 'DARK'
            });
        }
        
        // Request necessary permissions
        await adapter.requestPermissions();
        
        // Set up keyboard handling for better mobile experience
        if (adapter.isNative && window.Capacitor.Plugins.Keyboard) {
            this.setupKeyboardHandling();
        }
        
        // Enhance authentication for native apps
        this.enhanceAuthentication();
        
        // Improve audio recording experience
        this.enhanceAudioRecording();
    }
    
    setupKeyboardHandling() {
        const Keyboard = window.Capacitor.Plugins.Keyboard;
        
        Keyboard.addListener('keyboardWillShow', (info) => {
            document.body.style.transform = `translateY(-${info.keyboardHeight / 4}px)`;
        });
        
        Keyboard.addListener('keyboardWillHide', () => {
            document.body.style.transform = 'translateY(0)';
        });
    }
    
    enhanceAuthentication() {
        // Override existing auth functions to use secure storage
        const originalLogin = window.handleLogin;
        const originalLogout = window.handleLogout;
        
        if (originalLogin) {
            window.handleLogin = async (...args) => {
                const result = await originalLogin.apply(this, args);
                
                // If native app, migrate tokens to secure storage
                if (window.platformAdapter.isNative && result) {
                    await this.migrateTokensToSecureStorage();
                }
                
                return result;
            };
        }
        
        if (originalLogout) {
            window.handleLogout = async (...args) => {
                // Clear secure storage
                await window.platformAdapter.clearJWTTokens();
                return originalLogout.apply(this, args);
            };
        }
    }
    
    async migrateTokensToSecureStorage() {
        // Extract tokens from cookies and store securely
        const adapter = window.platformAdapter;
        const accessToken = await adapter.getTokenFromCookie('smriti_access_token');
        const refreshToken = await adapter.getTokenFromCookie('smriti_refresh_token');
        
        if (accessToken || refreshToken) {
            await adapter.setJWTTokens(accessToken, refreshToken);
            console.log('Tokens migrated to secure storage');
        }
    }
    
    enhanceAudioRecording() {
        // Add haptic feedback to recording controls
        const originalStartRecording = window.startRecording;
        const originalStopRecording = window.stopRecording;
        
        if (originalStartRecording) {
            window.startRecording = async (...args) => {
                await window.platformAdapter.hapticFeedback('medium');
                return originalStartRecording.apply(this, args);
            };
        }
        
        if (originalStopRecording) {
            window.stopRecording = async (...args) => {
                await window.platformAdapter.hapticFeedback('light');
                return originalStopRecording.apply(this, args);
            };
        }
    }
    
    // Enhanced audio recording using platform adapter
    async recordAudio() {
        const adapter = window.platformAdapter;
        
        try {
            const startResult = await adapter.startAudioRecording();
            if (!startResult.success) {
                throw new Error(startResult.error);
            }
            
            // Provide visual feedback
            await adapter.hapticFeedback('medium');
            
            return {
                stop: async () => {
                    const stopResult = await adapter.stopAudioRecording();
                    if (stopResult.success) {
                        await adapter.hapticFeedback('light');
                        
                        // Check audio quality to prevent garbage audio
                        if (stopResult.audioQuality && !stopResult.audioQuality.hasEnoughEnergy) {
                            console.warn('Audio quality check failed:', stopResult.audioQuality);
                            const iOS = /iPad|iPhone|iPod/.test(navigator.userAgent);
                            throw new Error(
                                iOS 
                                ? 'No speech detected. Please speak clearly and try again.'
                                : 'Audio too quiet. Please speak louder and try again.'
                            );
                        }
                        
                        return {
                            base64: stopResult.base64,
                            mimeType: stopResult.mimeType,
                            duration: stopResult.duration,
                            blob: stopResult.blob,
                            audioQuality: stopResult.audioQuality
                        };
                    } else {
                        throw new Error(stopResult.error);
                    }
                }
            };
        } catch (error) {
            await adapter.hapticFeedback('heavy');
            throw error;
        }
    }
    
    // Enhanced authentication with secure storage
    async authenticateWithSecureStorage() {
        const adapter = window.platformAdapter;
        const tokens = await adapter.getTokensWithFallback();
        
        if (tokens && tokens.access_token) {
            // Verify token with backend
            try {
                const response = await fetch('/api/v1/auth/verify', {
                    method: 'GET',
                    headers: {
                        'Authorization': `Bearer ${tokens.access_token}`,
                        'Content-Type': 'application/json'
                    },
                    credentials: adapter.isWeb ? 'include' : 'omit'
                });
                
                if (response.ok) {
                    return await response.json();
                } else if (response.status === 401 && tokens.refresh_token) {
                    // Try to refresh token
                    return await this.refreshTokenSecurely(tokens.refresh_token);
                }
            } catch (error) {
                console.error('Authentication failed:', error);
            }
        }
        
        return null;
    }
    
    async refreshTokenSecurely(refreshToken) {
        const adapter = window.platformAdapter;
        
        try {
            const response = await fetch('/api/v1/auth/refresh', {
                method: 'POST',
                headers: {
                    'Authorization': `Bearer ${refreshToken}`,
                    'Content-Type': 'application/json'
                },
                credentials: adapter.isWeb ? 'include' : 'omit'
            });
            
            if (response.ok) {
                const data = await response.json();
                
                // Store new tokens securely
                if (adapter.isNative && data.access_token) {
                    await adapter.setJWTTokens(data.access_token, refreshToken);
                }
                
                return data;
            }
        } catch (error) {
            console.error('Token refresh failed:', error);
        }
        
        return null;
    }
    
    dispatchEvent(eventName, data = {}) {
        const event = new CustomEvent(eventName, { detail: data });
        document.dispatchEvent(event);
    }
}

// Initialize native app when DOM is ready
console.log("🔧 Initializing Native App...");
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => {
        console.log("📱 DOM Ready - Creating Native App...");
        window.smritiNativeApp = new SmritiNativeApp();
    });
} else {
    console.log("📱 DOM Already Ready - Creating Native App...");
    window.smritiNativeApp = new SmritiNativeApp();
}