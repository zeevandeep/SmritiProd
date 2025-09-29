/**
 * Platform Abstraction Layer for Smriti
 * Provides unified APIs for web, iOS, and Android platforms
 */

console.log("🚀 Platform Adapter Script Loading...");

class PlatformAdapter {
    constructor() {
        this.isNative = window.Capacitor !== undefined;
        this.isWeb = !this.isNative;
        this.isIOS = this.isNative && window.Capacitor.getPlatform() === 'ios';
        this.isAndroid = this.isNative && window.Capacitor.getPlatform() === 'android';
        
        this.capabilities = {
            audio: this.checkAudioCapabilities(),
            secureStorage: this.checkSecureStorageCapabilities(),
            statusBar: this.checkStatusBarCapabilities(),
            haptics: this.checkHapticsCapabilities()
        };
        
        console.log('Platform initialized:', {
            isNative: this.isNative,
            isWeb: this.isWeb,
            platform: this.isNative ? window.Capacitor.getPlatform() : 'web',
            capabilities: this.capabilities
        });
    }
    
    // ==========================================
    // CAPABILITY DETECTION
    // ==========================================
    
    checkAudioCapabilities() {
        if (this.isNative && window.VoiceRecorder) {
            return { native: true, web: false };
        }
        return { 
            native: false, 
            web: navigator.mediaDevices && navigator.mediaDevices.getUserMedia 
        };
    }
    
    checkSecureStorageCapabilities() {
        if (this.isNative && window.Capacitor.Plugins.Preferences) {
            return true;
        }
        return typeof localStorage !== 'undefined';
    }
    
    checkStatusBarCapabilities() {
        return this.isNative && window.Capacitor.Plugins.StatusBar;
    }
    
    checkHapticsCapabilities() {
        return this.isNative && window.Capacitor.Plugins.Haptics;
    }
    
    // ==========================================
    // AUDIO RECORDING ABSTRACTION
    // ==========================================
    
    async startAudioRecording() {
        console.log('Starting audio recording on platform:', this.isNative ? 'native' : 'web');
        
        if (this.capabilities.audio.native && window.VoiceRecorder) {
            try {
                await window.VoiceRecorder.requestAudioRecordingPermission();
                await window.VoiceRecorder.startRecording();
                return { success: true, platform: 'native' };
            } catch (error) {
                console.error('Native audio recording failed:', error);
                return { success: false, error: error.message, platform: 'native' };
            }
        } else if (this.capabilities.audio.web) {
            try {
                this.mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true });
                this.mediaRecorder = new MediaRecorder(this.mediaStream);
                this.audioChunks = [];
                
                this.mediaRecorder.ondataavailable = (event) => {
                    this.audioChunks.push(event.data);
                };
                
                this.mediaRecorder.start();
                return { success: true, platform: 'web' };
            } catch (error) {
                console.error('Web audio recording failed:', error);
                return { success: false, error: error.message, platform: 'web' };
            }
        } else {
            return { success: false, error: 'Audio recording not supported', platform: 'unsupported' };
        }
    }
    
    async stopAudioRecording() {
        console.log('Stopping audio recording...');
        
        if (this.capabilities.audio.native && window.VoiceRecorder) {
            try {
                const result = await window.VoiceRecorder.stopRecording();
                return {
                    success: true,
                    platform: 'native',
                    base64: result.value.recordDataBase64,
                    mimeType: result.value.mimeType || 'audio/aac',
                    duration: result.value.msDuration / 1000
                };
            } catch (error) {
                console.error('Native stop recording failed:', error);
                return { success: false, error: error.message, platform: 'native' };
            }
        } else if (this.mediaRecorder && this.mediaRecorder.state === 'recording') {
            return new Promise((resolve) => {
                this.mediaRecorder.onstop = async () => {
                    const audioBlob = new Blob(this.audioChunks, { type: 'audio/webm' });
                    const base64 = await this.blobToBase64(audioBlob);
                    
                    // Stop media stream
                    if (this.mediaStream) {
                        this.mediaStream.getTracks().forEach(track => track.stop());
                    }
                    
                    resolve({
                        success: true,
                        platform: 'web',
                        blob: audioBlob,
                        base64: base64,
                        mimeType: 'audio/webm',
                        duration: 0 // Duration not available in web
                    });
                };
                
                this.mediaRecorder.stop();
            });
        } else {
            return { success: false, error: 'No active recording', platform: 'unknown' };
        }
    }
    
    // ==========================================
    // SECURE STORAGE ABSTRACTION
    // ==========================================
    
    async setSecureItem(key, value) {
        try {
            if (this.isNative && window.Capacitor.Plugins.Preferences) {
                await window.Capacitor.Plugins.Preferences.set({
                    key: key,
                    value: JSON.stringify(value)
                });
                return { success: true, platform: 'native' };
            } else {
                localStorage.setItem(key, JSON.stringify(value));
                return { success: true, platform: 'web' };
            }
        } catch (error) {
            console.error('Secure storage set failed:', error);
            return { success: false, error: error.message };
        }
    }
    
    async getSecureItem(key) {
        try {
            if (this.isNative && window.Capacitor.Plugins.Preferences) {
                const result = await window.Capacitor.Plugins.Preferences.get({ key: key });
                return { 
                    success: true, 
                    value: result.value ? JSON.parse(result.value) : null,
                    platform: 'native'
                };
            } else {
                const value = localStorage.getItem(key);
                return { 
                    success: true, 
                    value: value ? JSON.parse(value) : null,
                    platform: 'web'
                };
            }
        } catch (error) {
            console.error('Secure storage get failed:', error);
            return { success: false, error: error.message };
        }
    }
    
    async removeSecureItem(key) {
        try {
            if (this.isNative && window.Capacitor.Plugins.Preferences) {
                await window.Capacitor.Plugins.Preferences.remove({ key: key });
                return { success: true, platform: 'native' };
            } else {
                localStorage.removeItem(key);
                return { success: true, platform: 'web' };
            }
        } catch (error) {
            console.error('Secure storage remove failed:', error);
            return { success: false, error: error.message };
        }
    }
    
    // ==========================================
    // JWT TOKEN MANAGEMENT
    // ==========================================
    
    async setJWTTokens(accessToken, refreshToken) {
        const tokens = {
            access_token: accessToken,
            refresh_token: refreshToken,
            stored_at: Date.now()
        };
        
        return await this.setSecureItem('smriti_jwt_tokens', tokens);
    }
    
    async getJWTTokens() {
        const result = await this.getSecureItem('smriti_jwt_tokens');
        return result.success ? result.value : null;
    }
    
    async clearJWTTokens() {
        return await this.removeSecureItem('smriti_jwt_tokens');
    }
    
    // Cookie fallback for web compatibility
    async getTokenFromCookie(cookieName) {
        if (this.isWeb) {
            const cookies = document.cookie.split(';');
            for (let cookie of cookies) {
                const [name, value] = cookie.trim().split('=');
                if (name === cookieName) {
                    return decodeURIComponent(value);
                }
            }
        }
        return null;
    }
    
    async getTokensWithFallback() {
        // Try secure storage first
        let tokens = await this.getJWTTokens();
        
        // Fallback to cookies for web or if secure storage fails
        if (!tokens && this.isWeb) {
            const accessToken = await this.getTokenFromCookie('smriti_access_token');
            const refreshToken = await this.getTokenFromCookie('smriti_refresh_token');
            
            if (accessToken || refreshToken) {
                tokens = {
                    access_token: accessToken,
                    refresh_token: refreshToken,
                    stored_at: Date.now()
                };
                
                // Store in secure storage for next time
                if (tokens.access_token || tokens.refresh_token) {
                    await this.setJWTTokens(tokens.access_token, tokens.refresh_token);
                }
            }
        }
        
        return tokens;
    }
    
    // ==========================================
    // PLATFORM-SPECIFIC FEATURES
    // ==========================================
    
    async configureStatusBar(options = {}) {
        if (this.capabilities.statusBar) {
            try {
                const StatusBar = window.Capacitor.Plugins.StatusBar;
                await StatusBar.setBackgroundColor({ color: options.backgroundColor || '#4a5d6b' });
                await StatusBar.setStyle({ style: options.style || 'DARK' });
                return { success: true };
            } catch (error) {
                console.error('Status bar configuration failed:', error);
                return { success: false, error: error.message };
            }
        }
        return { success: false, error: 'Status bar not available' };
    }
    
    async hapticFeedback(type = 'medium') {
        if (this.capabilities.haptics) {
            try {
                const Haptics = window.Capacitor.Plugins.Haptics;
                switch (type) {
                    case 'light':
                        await Haptics.impact({ style: 'LIGHT' });
                        break;
                    case 'medium':
                        await Haptics.impact({ style: 'MEDIUM' });
                        break;
                    case 'heavy':
                        await Haptics.impact({ style: 'HEAVY' });
                        break;
                    case 'notification':
                        await Haptics.notification({ type: 'SUCCESS' });
                        break;
                    default:
                        await Haptics.impact({ style: 'MEDIUM' });
                }
                return { success: true };
            } catch (error) {
                console.error('Haptic feedback failed:', error);
                return { success: false, error: error.message };
            }
        }
        return { success: false, error: 'Haptics not available' };
    }
    
    // ==========================================
    // UTILITY METHODS
    // ==========================================
    
    async blobToBase64(blob) {
        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => {
                const base64 = reader.result.split(',')[1];
                resolve(base64);
            };
            reader.onerror = reject;
            reader.readAsDataURL(blob);
        });
    }
    
    async requestPermissions() {
        if (this.isNative) {
            try {
                // Request audio recording permission
                if (window.VoiceRecorder) {
                    await window.VoiceRecorder.requestAudioRecordingPermission();
                }
                return { success: true };
            } catch (error) {
                console.error('Permission request failed:', error);
                return { success: false, error: error.message };
            }
        }
        return { success: true, message: 'No permissions needed for web' };
    }
}

// Initialize platform adapter globally
console.log("🔧 Initializing Platform Adapter...");
window.platformAdapter = new PlatformAdapter();
console.log("✅ Platform Adapter Ready:", window.platformAdapter);