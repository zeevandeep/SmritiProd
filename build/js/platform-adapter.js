/**
 * Platform Abstraction Layer for Smriti
 * Provides unified APIs that work across web, iOS, and Android
 */

class PlatformAdapter {
    constructor() {
        this.isNative = window.Capacitor?.isNativePlatform() || false;
        this.isIOS = window.Capacitor?.getPlatform() === 'ios';
        this.isAndroid = window.Capacitor?.getPlatform() === 'android';
        this.isWeb = !this.isNative;
        
        this.capabilities = {
            nativeAudio: this.isNative && window.VoiceRecorder,
            secureStorage: this.isNative && window.Capacitor?.Plugins?.Preferences,
            fileSystem: this.isNative && window.Capacitor?.Plugins?.Filesystem,
            statusBar: this.isNative && window.Capacitor?.Plugins?.StatusBar,
            keyboard: this.isNative && window.Capacitor?.Plugins?.Keyboard
        };
        
        console.log('Platform Adapter initialized:', {
            platform: this.isNative ? (this.isIOS ? 'iOS' : 'Android') : 'Web',
            capabilities: this.capabilities
        });
    }
    
    // ==========================================
    // AUDIO RECORDING ABSTRACTION
    // ==========================================
    
    async requestAudioPermissions() {
        if (this.capabilities.nativeAudio) {
            try {
                const hasPermission = await window.VoiceRecorder.hasAudioRecordingPermission();
                if (!hasPermission.value) {
                    const permission = await window.VoiceRecorder.requestAudioRecordingPermission();
                    return permission.value;
                }
                return true;
            } catch (error) {
                console.error('Error requesting native audio permissions:', error);
                return false;
            }
        } else {
            // Web - use MediaDevices API
            try {
                const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
                stream.getTracks().forEach(track => track.stop()); // Stop immediately after permission
                return true;
            } catch (error) {
                console.error('Error requesting web audio permissions:', error);
                return false;
            }
        }
    }
    
    async startAudioRecording() {
        if (this.capabilities.nativeAudio) {
            return await this._startNativeRecording();
        } else {
            return await this._startWebRecording();
        }
    }
    
    async stopAudioRecording() {
        if (this.capabilities.nativeAudio) {
            return await this._stopNativeRecording();
        } else {
            return await this._stopWebRecording();
        }
    }
    
    async _startNativeRecording() {
        try {
            await window.VoiceRecorder.startRecording();
            return {
                success: true,
                platform: 'native'
            };
        } catch (error) {
            console.error('Native recording start failed:', error);
            return {
                success: false,
                error: error.message,
                platform: 'native'
            };
        }
    }
    
    async _startWebRecording() {
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ 
                audio: {
                    echoCancellation: true,
                    noiseSuppression: true,
                    autoGainControl: true
                }
            });
            
            this.mediaRecorder = new MediaRecorder(stream, {
                mimeType: this._getBestWebMimeType()
            });
            
            this.audioChunks = [];
            this.mediaRecorder.ondataavailable = (event) => {
                if (event.data.size > 0) {
                    this.audioChunks.push(event.data);
                }
            };
            
            this.mediaRecorder.start();
            
            return {
                success: true,
                platform: 'web'
            };
        } catch (error) {
            console.error('Web recording start failed:', error);
            return {
                success: false,
                error: error.message,
                platform: 'web'
            };
        }
    }
    
    async _stopNativeRecording() {
        try {
            const result = await window.VoiceRecorder.stopRecording();
            return {
                success: true,
                platform: 'native',
                audioData: {
                    base64: result.value.recordDataBase64,
                    mimeType: result.value.mimeType,
                    format: 'base64'
                }
            };
        } catch (error) {
            console.error('Native recording stop failed:', error);
            return {
                success: false,
                error: error.message,
                platform: 'native'
            };
        }
    }
    
    async _stopWebRecording() {
        return new Promise((resolve) => {
            if (!this.mediaRecorder) {
                resolve({
                    success: false,
                    error: 'No active recording',
                    platform: 'web'
                });
                return;
            }
            
            this.mediaRecorder.onstop = async () => {
                try {
                    const audioBlob = new Blob(this.audioChunks, { 
                        type: this.mediaRecorder.mimeType 
                    });
                    
                    const base64 = await this._blobToBase64(audioBlob);
                    
                    resolve({
                        success: true,
                        platform: 'web',
                        audioData: {
                            base64: base64.split(',')[1], // Remove data:mime;base64, prefix
                            mimeType: audioBlob.type,
                            format: 'base64',
                            blob: audioBlob
                        }
                    });
                } catch (error) {
                    resolve({
                        success: false,
                        error: error.message,
                        platform: 'web'
                    });
                }
            };
            
            this.mediaRecorder.stop();
            
            // Stop all tracks to release microphone
            if (this.mediaRecorder.stream) {
                this.mediaRecorder.stream.getTracks().forEach(track => track.stop());
            }
        });
    }
    
    _getBestWebMimeType() {
        const types = [
            'audio/webm;codecs=opus',
            'audio/webm',
            'audio/mp4',
            'audio/ogg;codecs=opus',
            'audio/wav'
        ];
        
        for (const type of types) {
            if (MediaRecorder.isTypeSupported(type)) {
                return type;
            }
        }
        
        return 'audio/webm'; // Fallback
    }
    
    async _blobToBase64(blob) {
        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(reader.result);
            reader.onerror = reject;
            reader.readAsDataURL(blob);
        });
    }
    
    // ==========================================
    // SECURE STORAGE ABSTRACTION
    // ==========================================
    
    async setSecureItem(key, value) {
        if (this.capabilities.secureStorage) {
            try {
                await window.Capacitor.Plugins.Preferences.set({
                    key: key,
                    value: JSON.stringify(value)
                });
                return { success: true, platform: 'native' };
            } catch (error) {
                console.error('Native storage set failed:', error);
                return { success: false, error: error.message, platform: 'native' };
            }
        } else {
            try {
                localStorage.setItem(key, JSON.stringify(value));
                return { success: true, platform: 'web' };
            } catch (error) {
                console.error('Web storage set failed:', error);
                return { success: false, error: error.message, platform: 'web' };
            }
        }
    }
    
    async getSecureItem(key) {
        if (this.capabilities.secureStorage) {
            try {
                const result = await window.Capacitor.Plugins.Preferences.get({ key });
                return { 
                    success: true, 
                    value: result.value ? JSON.parse(result.value) : null,
                    platform: 'native'
                };
            } catch (error) {
                console.error('Native storage get failed:', error);
                return { success: false, error: error.message, platform: 'native' };
            }
        } else {
            try {
                const value = localStorage.getItem(key);
                return { 
                    success: true, 
                    value: value ? JSON.parse(value) : null,
                    platform: 'web'
                };
            } catch (error) {
                console.error('Web storage get failed:', error);
                return { success: false, error: error.message, platform: 'web' };
            }
        }
    }
    
    async removeSecureItem(key) {
        if (this.capabilities.secureStorage) {
            try {
                await window.Capacitor.Plugins.Preferences.remove({ key });
                return { success: true, platform: 'native' };
            } catch (error) {
                console.error('Native storage remove failed:', error);
                return { success: false, error: error.message, platform: 'native' };
            }
        } else {
            try {
                localStorage.removeItem(key);
                return { success: true, platform: 'web' };
            } catch (error) {
                console.error('Web storage remove failed:', error);
                return { success: false, error: error.message, platform: 'web' };
            }
        }
    }
    
    async clearSecureStorage() {
        if (this.capabilities.secureStorage) {
            try {
                await window.Capacitor.Plugins.Preferences.clear();
                return { success: true, platform: 'native' };
            } catch (error) {
                console.error('Native storage clear failed:', error);
                return { success: false, error: error.message, platform: 'native' };
            }
        } else {
            try {
                localStorage.clear();
                return { success: true, platform: 'web' };
            } catch (error) {
                console.error('Web storage clear failed:', error);
                return { success: false, error: error.message, platform: 'web' };
            }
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
    
    async getAccessToken() {
        const tokens = await this.getJWTTokens();
        return tokens?.access_token || null;
    }
    
    async getRefreshToken() {
        const tokens = await this.getJWTTokens();
        return tokens?.refresh_token || null;
    }
    
    async clearJWTTokens() {
        return await this.removeSecureItem('smriti_jwt_tokens');
    }
    
    async isTokenStorageAvailable() {
        return this.capabilities.secureStorage || typeof localStorage !== 'undefined';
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
                await window.Capacitor.Plugins.StatusBar.setStyle({ 
                    style: options.style || 'DEFAULT' 
                });
                
                if (options.backgroundColor) {
                    await window.Capacitor.Plugins.StatusBar.setBackgroundColor({ 
                        color: options.backgroundColor 
                    });
                }
                
                return { success: true, platform: 'native' };
            } catch (error) {
                console.error('Status bar configuration failed:', error);
                return { success: false, error: error.message, platform: 'native' };
            }
        } else {
            // Web - use meta theme-color
            try {
                if (options.backgroundColor) {
                    let metaTag = document.querySelector('meta[name="theme-color"]');
                    if (!metaTag) {
                        metaTag = document.createElement('meta');
                        metaTag.name = 'theme-color';
                        document.head.appendChild(metaTag);
                    }
                    metaTag.content = options.backgroundColor;
                }
                return { success: true, platform: 'web' };
            } catch (error) {
                return { success: false, error: error.message, platform: 'web' };
            }
        }
    }
    
    async setupKeyboardHandling(callbacks = {}) {
        if (this.capabilities.keyboard) {
            try {
                const { Keyboard } = window.Capacitor.Plugins;
                
                if (callbacks.onShow) {
                    Keyboard.addListener('keyboardWillShow', callbacks.onShow);
                }
                
                if (callbacks.onHide) {
                    Keyboard.addListener('keyboardWillHide', callbacks.onHide);
                }
                
                return { success: true, platform: 'native' };
            } catch (error) {
                console.error('Keyboard setup failed:', error);
                return { success: false, error: error.message, platform: 'native' };
            }
        } else {
            // Web - use viewport events and visual viewport API
            try {
                if (callbacks.onShow || callbacks.onHide) {
                    let initialViewportHeight = window.innerHeight;
                    
                    const handleViewportChange = () => {
                        const currentHeight = window.innerHeight;
                        const heightDifference = initialViewportHeight - currentHeight;
                        
                        if (heightDifference > 150 && callbacks.onShow) { // Keyboard likely shown
                            callbacks.onShow({ keyboardHeight: heightDifference });
                        } else if (heightDifference <= 150 && callbacks.onHide) { // Keyboard likely hidden
                            callbacks.onHide();
                        }
                    };
                    
                    window.addEventListener('resize', handleViewportChange);
                    
                    // Use Visual Viewport API if available
                    if (window.visualViewport) {
                        window.visualViewport.addEventListener('resize', handleViewportChange);
                    }
                }
                
                return { success: true, platform: 'web' };
            } catch (error) {
                return { success: false, error: error.message, platform: 'web' };
            }
        }
    }
    
    // ==========================================
    // UTILITY METHODS
    // ==========================================
    
    getPlatformInfo() {
        return {
            isNative: this.isNative,
            isIOS: this.isIOS,
            isAndroid: this.isAndroid,
            isWeb: this.isWeb,
            platform: this.isNative ? (this.isIOS ? 'ios' : 'android') : 'web',
            capabilities: this.capabilities,
            userAgent: navigator.userAgent,
            language: navigator.language
        };
    }
    
    isFeatureSupported(feature) {
        return this.capabilities[feature] || false;
    }
    
    async getDeviceInfo() {
        if (this.isNative && window.Capacitor.Plugins.Device) {
            try {
                return await window.Capacitor.Plugins.Device.getInfo();
            } catch (error) {
                console.error('Failed to get device info:', error);
            }
        }
        
        // Web fallback
        return {
            platform: 'web',
            operatingSystem: navigator.platform,
            model: 'Web Browser',
            isVirtual: false,
            webViewVersion: navigator.userAgent
        };
    }
    
    // ==========================================
    // HAPTIC FEEDBACK (BONUS)
    // ==========================================
    
    async hapticFeedback(type = 'impact') {
        if (this.isNative && window.Capacitor.Plugins.Haptics) {
            try {
                const { Haptics, ImpactStyle } = window.Capacitor.Plugins;
                
                switch (type) {
                    case 'light':
                        await Haptics.impact({ style: ImpactStyle.Light });
                        break;
                    case 'medium':
                        await Haptics.impact({ style: ImpactStyle.Medium });
                        break;
                    case 'heavy':
                        await Haptics.impact({ style: ImpactStyle.Heavy });
                        break;
                    case 'selection':
                        await Haptics.selectionStart();
                        break;
                    case 'notification':
                        await Haptics.notification({ type: 'SUCCESS' });
                        break;
                    default:
                        await Haptics.impact({ style: ImpactStyle.Medium });
                }
                
                return { success: true, platform: 'native' };
            } catch (error) {
                console.error('Haptic feedback failed:', error);
                return { success: false, error: error.message, platform: 'native' };
            }
        } else {
            // Web - use vibration API if available
            try {
                if (navigator.vibrate) {
                    const patterns = {
                        light: [10],
                        medium: [20],
                        heavy: [50],
                        selection: [5],
                        notification: [10, 100, 10]
                    };
                    
                    navigator.vibrate(patterns[type] || patterns.medium);
                    return { success: true, platform: 'web' };
                } else {
                    return { success: false, error: 'Vibration not supported', platform: 'web' };
                }
            } catch (error) {
                return { success: false, error: error.message, platform: 'web' };
            }
        }
    }
}

// Create global platform adapter instance
window.platformAdapter = new PlatformAdapter();

export default PlatformAdapter;