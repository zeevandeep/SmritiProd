/**
 * Smriti Native App - Main Application Logic
 * Handles authentication, voice recording, and API communication
 */

class SmritiApp {
    constructor() {
        this.apiBase = window.location.origin.includes('localhost') 
            ? 'http://localhost:5000' 
            : window.location.origin;
        
        this.isNative = window.Capacitor?.isNativePlatform();
        this.currentUser = null;
        this.isRecording = false;
        this.recordingStartTime = null;
        this.audioRecorder = null;
        
        this.init();
    }
    
    async init() {
        console.log('Initializing Smriti App...');
        console.log('Platform Info:', window.platformAdapter.getPlatformInfo());
        console.log('API Base:', this.apiBase);
        
        // Initialize platform features
        await this.initPlatformFeatures();
        
        // Check authentication status
        await this.checkAuth();
        
        // Set up event listeners
        this.setupEventListeners();
        
        // Hide loading screen
        setTimeout(() => {
            document.getElementById('loading-screen').classList.add('hidden');
        }, 1500);
    }
    
    async initPlatformFeatures() {
        try {
            // Configure status bar
            await window.platformAdapter.configureStatusBar({
                style: 'DEFAULT',
                backgroundColor: '#4a5d6b'
            });
            
            // Setup keyboard handling
            await window.platformAdapter.setupKeyboardHandling({
                onShow: () => {
                    document.body.classList.add('keyboard-open');
                },
                onHide: () => {
                    document.body.classList.remove('keyboard-open');
                }
            });
            
            // Request audio permissions
            const audioPermission = await window.platformAdapter.requestAudioPermissions();
            if (!audioPermission) {
                console.warn('Audio permissions not granted');
            }
            
            console.log('Platform features initialized successfully');
        } catch (error) {
            console.warn('Error initializing platform features:', error);
        }
    }
    
    async checkAuth() {
        try {
            // Try to get stored tokens
            const tokens = await window.platformAdapter.getTokensWithFallback();
            
            if (tokens && tokens.access_token) {
                // Try API call with stored access token
                const response = await this.makeAuthenticatedRequest('/api/v1/auth/verify');
                
                if (response && response.ok) {
                    const userData = await response.json();
                    this.currentUser = userData;
                    this.showMainScreen();
                    return;
                }
            }
            
            // If tokens exist but access token failed, try refresh
            if (tokens && tokens.refresh_token) {
                const refreshed = await this.refreshTokens(tokens.refresh_token);
                if (refreshed) {
                    // Try auth verification again
                    const response = await this.makeAuthenticatedRequest('/api/v1/auth/verify');
                    if (response && response.ok) {
                        const userData = await response.json();
                        this.currentUser = userData;
                        this.showMainScreen();
                        return;
                    }
                }
            }
            
            // No valid authentication found
            await window.platformAdapter.clearJWTTokens();
            this.showAuthScreen();
            
        } catch (error) {
            console.log('Auth check failed:', error);
            this.showAuthScreen();
        }
    }
    
    setupEventListeners() {
        // Authentication forms
        document.getElementById('loginForm').addEventListener('submit', (e) => {
            e.preventDefault();
            this.handleLogin();
        });
        
        document.getElementById('signupForm').addEventListener('submit', (e) => {
            e.preventDefault();
            this.handleSignup();
        });
        
        // Recording button
        document.getElementById('record-button').addEventListener('click', () => {
            this.toggleRecording();
        });
        
        // Navigation
        document.querySelectorAll('.nav-item').forEach(item => {
            item.addEventListener('click', (e) => {
                e.preventDefault();
                this.handleNavigation(item.dataset.screen);
            });
        });
    }
    
    showAuthScreen() {
        document.getElementById('auth-screen').classList.remove('hidden');
        document.getElementById('main-screen').classList.add('hidden');
    }
    
    showMainScreen() {
        document.getElementById('auth-screen').classList.add('hidden');
        document.getElementById('main-screen').classList.remove('hidden');
    }
    
    async handleLogin() {
        const email = document.getElementById('email').value;
        const password = document.getElementById('password').value;
        
        if (!email || !password) {
            this.showError('Please fill in all fields');
            return;
        }
        
        this.setLoginLoading(true);
        
        try {
            const formData = new FormData();
            formData.append('email', email);
            formData.append('password', password);
            
            const response = await fetch(`${this.apiBase}/login`, {
                method: 'POST',
                credentials: 'include',
                body: formData
            });
            
            if (response.ok) {
                // For native apps, extract tokens from response cookies and store securely
                if (window.platformAdapter.isNative) {
                    const setCookieHeaders = response.headers.get('set-cookie');
                    if (setCookieHeaders) {
                        const tokens = this.extractTokensFromSetCookieHeader(setCookieHeaders);
                        if (tokens.accessToken || tokens.refreshToken) {
                            await window.platformAdapter.setJWTTokens(tokens.accessToken, tokens.refreshToken);
                        }
                    }
                }
                
                // Verify authentication worked
                await this.checkAuth();
            } else {
                const errorText = await response.text();
                this.showError('Invalid email or password');
            }
        } catch (error) {
            console.error('Login error:', error);
            this.showError('Connection error. Please try again.');
        } finally {
            this.setLoginLoading(false);
        }
    }
    
    async handleSignup() {
        const email = document.getElementById('signup-email').value;
        const password = document.getElementById('signup-password').value;
        const confirmPassword = document.getElementById('confirm-password').value;
        const displayName = document.getElementById('display-name').value;
        
        if (!email || !password || !confirmPassword || !displayName) {
            this.showError('Please fill in all fields');
            return;
        }
        
        if (password !== confirmPassword) {
            this.showError('Passwords do not match');
            return;
        }
        
        if (password.length < 8) {
            this.showError('Password must be at least 8 characters long');
            return;
        }
        
        this.setSignupLoading(true);
        
        try {
            const formData = new FormData();
            formData.append('email', email);
            formData.append('password', password);
            formData.append('confirm_password', confirmPassword);
            formData.append('display_name', displayName);
            
            const response = await fetch(`${this.apiBase}/signup`, {
                method: 'POST',
                credentials: 'include',
                body: formData
            });
            
            if (response.ok) {
                // For native apps, extract tokens from response cookies and store securely
                if (window.platformAdapter.isNative) {
                    const setCookieHeaders = response.headers.get('set-cookie');
                    if (setCookieHeaders) {
                        const tokens = this.extractTokensFromSetCookieHeader(setCookieHeaders);
                        if (tokens.accessToken || tokens.refreshToken) {
                            await window.platformAdapter.setJWTTokens(tokens.accessToken, tokens.refreshToken);
                        }
                    }
                }
                
                // Verify authentication worked
                await this.checkAuth();
            } else {
                const errorText = await response.text();
                if (errorText.includes('already registered')) {
                    this.showError('Email already registered. Please use a different email or sign in.');
                } else {
                    this.showError('Registration failed. Please try again.');
                }
            }
        } catch (error) {
            console.error('Signup error:', error);
            this.showError('Connection error. Please try again.');
        } finally {
            this.setSignupLoading(false);
        }
    }
    
    async toggleRecording() {
        if (this.isRecording) {
            await this.stopRecording();
        } else {
            await this.startRecording();
        }
    }
    
    async startRecording() {
        try {
            const recordButton = document.getElementById('record-button');
            const statusText = document.getElementById('recording-status');
            
            // Add haptic feedback
            await window.platformAdapter.hapticFeedback('light');
            
            // Start recording using platform adapter
            const result = await window.platformAdapter.startAudioRecording();
            
            if (!result.success) {
                throw new Error(result.error || 'Failed to start recording');
            }
            
            this.isRecording = true;
            this.recordingStartTime = Date.now();
            
            recordButton.classList.add('recording');
            recordButton.innerHTML = '<i class="bi bi-stop-fill"></i>';
            statusText.textContent = 'Recording... Tap to stop';
            
            // Update recording duration
            this.recordingInterval = setInterval(() => {
                const duration = Math.floor((Date.now() - this.recordingStartTime) / 1000);
                statusText.textContent = `Recording... ${this.formatDuration(duration)} - Tap to stop`;
            }, 1000);
            
            console.log(`Recording started on ${result.platform} platform`);
            
        } catch (error) {
            console.error('Error starting recording:', error);
            this.showError('Unable to access microphone. Please check permissions.');
        }
    }
    
    async stopRecording() {
        try {
            // Add haptic feedback
            await window.platformAdapter.hapticFeedback('medium');
            
            // Stop recording using platform adapter
            const result = await window.platformAdapter.stopAudioRecording();
            
            if (!result.success) {
                throw new Error(result.error || 'Failed to stop recording');
            }
            
            const audioData = {
                ...result.audioData,
                duration: Math.floor((Date.now() - this.recordingStartTime) / 1000)
            };
            
            this.isRecording = false;
            clearInterval(this.recordingInterval);
            
            const recordButton = document.getElementById('record-button');
            const statusText = document.getElementById('recording-status');
            
            recordButton.classList.remove('recording');
            recordButton.innerHTML = '<i class="bi bi-mic-fill"></i>';
            recordButton.disabled = true;
            statusText.textContent = 'Processing your reflection...';
            
            console.log(`Recording stopped on ${result.platform} platform`);
            
            // Send audio to backend for processing
            await this.processAudio(audioData);
            
        } catch (error) {
            console.error('Error stopping recording:', error);
            this.showError('Error processing recording. Please try again.');
        } finally {
            // Reset UI
            const recordButton = document.getElementById('record-button');
            const statusText = document.getElementById('recording-status');
            
            recordButton.disabled = false;
            recordButton.classList.remove('recording');
            recordButton.innerHTML = '<i class="bi bi-mic-fill"></i>';
            statusText.textContent = 'Tap to start voice journaling';
        }
    }
    
    async processAudio(audioData) {
        try {
            // Convert base64 to blob (use existing blob if available from web recording)
            const audioBlob = audioData.blob || this.base64ToBlob(audioData.base64, audioData.mimeType);
            
            // Create form data
            const formData = new FormData();
            formData.append('audio', audioBlob, `recording_${Date.now()}.${this.getFileExtension(audioData.mimeType)}`);
            formData.append('duration_seconds', audioData.duration.toString());
            
            // Get authentication token for native apps, use credentials for web
            let headers = {};
            if (window.platformAdapter.isNative) {
                const tokens = await window.platformAdapter.getTokensWithFallback();
                if (tokens && tokens.access_token) {
                    headers['Authorization'] = `Bearer ${tokens.access_token}`;
                }
            }
            
            // Send to backend
            const response = await fetch(`${this.apiBase}/api/v1/sessions/upload`, {
                method: 'POST',
                credentials: window.platformAdapter.isWeb ? 'include' : 'omit',
                headers,
                body: formData
            });
            
            if (response.ok) {
                const result = await response.json();
                this.addMessage('user', `🎤 Voice recording (${this.formatDuration(audioData.duration)})`);
                this.addMessage('assistant', 'Thank you for sharing your thoughts. I\'m processing your reflection and will generate insights soon.');
                
                // Success haptic feedback
                await window.platformAdapter.hapticFeedback('notification');
                
                console.log('Audio processed successfully:', result);
            } else if (response.status === 401) {
                // Unauthorized - try to refresh token and retry
                const tokens = await window.platformAdapter.getTokensWithFallback();
                if (tokens && tokens.refresh_token) {
                    const refreshed = await this.refreshTokens(tokens.refresh_token);
                    if (refreshed) {
                        // Retry the upload with new token
                        await this.processAudio(audioData);
                        return;
                    }
                }
                
                // Refresh failed - redirect to login
                this.showError('Session expired. Please log in again.');
                this.showAuthScreen();
            } else {
                throw new Error(`Server error: ${response.status}`);
            }
            
        } catch (error) {
            console.error('Error processing audio:', error);
            this.showError('Failed to process recording. Please try again.');
            
            // Error haptic feedback
            await window.platformAdapter.hapticFeedback('heavy');
        }
    }
    
    addMessage(type, content) {
        const container = document.getElementById('messages-container');
        const messageDiv = document.createElement('div');
        messageDiv.className = `message ${type}`;
        messageDiv.textContent = content;
        container.appendChild(messageDiv);
        container.scrollTop = container.scrollHeight;
    }
    
    base64ToBlob(base64, mimeType) {
        const byteCharacters = atob(base64);
        const byteNumbers = new Array(byteCharacters.length);
        for (let i = 0; i < byteCharacters.length; i++) {
            byteNumbers[i] = byteCharacters.charCodeAt(i);
        }
        const byteArray = new Uint8Array(byteNumbers);
        return new Blob([byteArray], { type: mimeType });
    }
    
    getFileExtension(mimeType) {
        const extensions = {
            'audio/webm': 'webm',
            'audio/mp4': 'm4a',
            'audio/ogg': 'ogg',
            'audio/wav': 'wav',
            'audio/x-m4a': 'm4a'
        };
        return extensions[mimeType] || 'webm';
    }
    
    // Authentication helper methods
    async makeAuthenticatedRequest(endpoint, options = {}) {
        const tokens = await window.platformAdapter.getTokensWithFallback();
        
        if (!tokens || !tokens.access_token) {
            throw new Error('No access token available');
        }
        
        const headers = {
            'Authorization': `Bearer ${tokens.access_token}`,
            'Content-Type': 'application/json',
            ...options.headers
        };
        
        return fetch(`${this.apiBase}${endpoint}`, {
            ...options,
            headers,
            credentials: window.platformAdapter.isWeb ? 'include' : 'omit'
        });
    }
    
    async refreshTokens(refreshToken) {
        try {
            const response = await fetch(`${this.apiBase}/api/v1/auth/refresh`, {
                method: 'POST',
                credentials: window.platformAdapter.isWeb ? 'include' : 'omit',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${refreshToken}`
                }
            });
            
            if (response.ok) {
                const data = await response.json();
                
                if (window.platformAdapter.isNative && data.access_token) {
                    // Store new tokens securely
                    await window.platformAdapter.setJWTTokens(data.access_token, refreshToken);
                }
                
                return true;
            }
            
            return false;
        } catch (error) {
            console.error('Token refresh failed:', error);
            return false;
        }
    }
    
    extractTokensFromSetCookieHeader(setCookieHeader) {
        const tokens = {
            accessToken: null,
            refreshToken: null
        };
        
        // This is a simplified parser - in production you'd want more robust parsing
        if (setCookieHeader.includes('smriti_access_token')) {
            const match = setCookieHeader.match(/smriti_access_token=([^;]+)/);
            if (match) {
                tokens.accessToken = decodeURIComponent(match[1]);
            }
        }
        
        if (setCookieHeader.includes('smriti_refresh_token')) {
            const match = setCookieHeader.match(/smriti_refresh_token=([^;]+)/);
            if (match) {
                tokens.refreshToken = decodeURIComponent(match[1]);
            }
        }
        
        return tokens;
    }
    
    async logout() {
        try {
            // Clear local tokens
            await window.platformAdapter.clearJWTTokens();
            
            // Notify server
            await fetch(`${this.apiBase}/api/v1/auth/logout`, {
                method: 'POST',
                credentials: window.platformAdapter.isWeb ? 'include' : 'omit'
            });
            
            // Reset app state
            this.currentUser = null;
            this.showAuthScreen();
            
        } catch (error) {
            console.error('Logout error:', error);
            // Still clear local state even if server call fails
            this.currentUser = null;
            this.showAuthScreen();
        }
    }
    
    formatDuration(seconds) {
        const mins = Math.floor(seconds / 60);
        const secs = seconds % 60;
        return `${mins}:${secs.toString().padStart(2, '0')}`;
    }
    
    setLoginLoading(loading) {
        const button = document.querySelector('#loginForm button');
        const text = button.querySelector('.login-text');
        const spinner = button.querySelector('.login-spinner');
        
        button.disabled = loading;
        if (loading) {
            text.textContent = 'Signing In...';
            spinner.classList.remove('hidden');
        } else {
            text.textContent = 'Sign In';
            spinner.classList.add('hidden');
        }
    }
    
    setSignupLoading(loading) {
        const button = document.querySelector('#signupForm button');
        const text = button.querySelector('.signup-text');
        const spinner = button.querySelector('.signup-spinner');
        
        button.disabled = loading;
        if (loading) {
            text.textContent = 'Creating Account...';
            spinner.classList.remove('hidden');
        } else {
            text.textContent = 'Create Account';
            spinner.classList.add('hidden');
        }
    }
    
    showError(message) {
        const errorDiv = document.getElementById('auth-error');
        errorDiv.textContent = message;
        errorDiv.classList.remove('hidden');
        
        // Hide error after 5 seconds
        setTimeout(() => {
            errorDiv.classList.add('hidden');
        }, 5000);
    }
    
    handleNavigation(screen) {
        // Update active nav item
        document.querySelectorAll('.nav-item').forEach(item => {
            item.classList.remove('active');
        });
        document.querySelector(`[data-screen="${screen}"]`).classList.add('active');
        
        // For now, just log the navigation
        console.log('Navigate to:', screen);
        // TODO: Implement different screens (entries, reflections, discover)
    }
}

// Global functions for auth screen switching
window.showLogin = function() {
    document.getElementById('login-form').classList.remove('hidden');
    document.getElementById('signup-form').classList.add('hidden');
    document.getElementById('auth-error').classList.add('hidden');
};

window.showSignup = function() {
    document.getElementById('login-form').classList.add('hidden');
    document.getElementById('signup-form').classList.remove('hidden');
    document.getElementById('auth-error').classList.add('hidden');
};

// Initialize app when DOM is ready
document.addEventListener('DOMContentLoaded', () => {
    window.smritiApp = new SmritiApp();
});