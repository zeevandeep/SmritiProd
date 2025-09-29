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
        console.log('Platform:', this.isNative ? 'Native' : 'Web');
        console.log('API Base:', this.apiBase);
        
        // Initialize Capacitor plugins if available
        if (this.isNative) {
            await this.initCapacitorPlugins();
        }
        
        // Check authentication status
        await this.checkAuth();
        
        // Set up event listeners
        this.setupEventListeners();
        
        // Hide loading screen
        setTimeout(() => {
            document.getElementById('loading-screen').classList.add('hidden');
        }, 1500);
    }
    
    async initCapacitorPlugins() {
        try {
            // Initialize voice recorder
            if (window.VoiceRecorder) {
                console.log('Voice recorder available');
                // Request permissions
                const hasPermission = await window.VoiceRecorder.hasAudioRecordingPermission();
                if (!hasPermission.value) {
                    await window.VoiceRecorder.requestAudioRecordingPermission();
                }
            }
            
            // Initialize other plugins
            if (window.Capacitor.Plugins.StatusBar) {
                await window.Capacitor.Plugins.StatusBar.setStyle({ style: 'DEFAULT' });
            }
            
        } catch (error) {
            console.warn('Error initializing Capacitor plugins:', error);
        }
    }
    
    async checkAuth() {
        try {
            const response = await fetch(`${this.apiBase}/api/v1/auth/verify`, {
                method: 'GET',
                credentials: 'include',
                headers: {
                    'Content-Type': 'application/json'
                }
            });
            
            if (response.ok) {
                const userData = await response.json();
                this.currentUser = userData;
                this.showMainScreen();
            } else {
                this.showAuthScreen();
            }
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
                // Check if it's a redirect response
                if (response.redirected || response.url.includes('/reflect')) {
                    await this.checkAuth(); // Re-verify auth and show main screen
                } else {
                    this.showError('Login failed. Please try again.');
                }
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
                // Check if it's a redirect response
                if (response.redirected || response.url.includes('/reflect')) {
                    await this.checkAuth(); // Re-verify auth and show main screen
                } else {
                    this.showError('Signup failed. Please try again.');
                }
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
            
            if (this.isNative && window.VoiceRecorder) {
                // Use native voice recorder
                await window.VoiceRecorder.startRecording();
                console.log('Native recording started');
            } else {
                // Use web MediaRecorder API
                const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
                this.audioRecorder = new MediaRecorder(stream);
                this.audioRecorder.start();
                console.log('Web recording started');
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
            
        } catch (error) {
            console.error('Error starting recording:', error);
            this.showError('Unable to access microphone. Please check permissions.');
        }
    }
    
    async stopRecording() {
        try {
            let audioData = null;
            
            if (this.isNative && window.VoiceRecorder) {
                // Use native voice recorder
                const result = await window.VoiceRecorder.stopRecording();
                audioData = {
                    base64: result.value.recordDataBase64,
                    mimeType: result.value.mimeType,
                    duration: Math.floor((Date.now() - this.recordingStartTime) / 1000)
                };
                console.log('Native recording stopped');
            } else {
                // Use web MediaRecorder API
                audioData = await new Promise((resolve) => {
                    this.audioRecorder.addEventListener('dataavailable', (event) => {
                        const reader = new FileReader();
                        reader.onload = () => {
                            resolve({
                                base64: reader.result.split(',')[1],
                                mimeType: event.data.type,
                                duration: Math.floor((Date.now() - this.recordingStartTime) / 1000)
                            });
                        };
                        reader.readAsDataURL(event.data);
                    });
                    this.audioRecorder.stop();
                });
                console.log('Web recording stopped');
            }
            
            this.isRecording = false;
            clearInterval(this.recordingInterval);
            
            const recordButton = document.getElementById('record-button');
            const statusText = document.getElementById('recording-status');
            
            recordButton.classList.remove('recording');
            recordButton.innerHTML = '<i class="bi bi-mic-fill"></i>';
            recordButton.disabled = true;
            statusText.textContent = 'Processing your reflection...';
            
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
            // Convert base64 to blob
            const audioBlob = this.base64ToBlob(audioData.base64, audioData.mimeType);
            
            // Create form data
            const formData = new FormData();
            formData.append('audio', audioBlob, 'recording.webm');
            formData.append('duration_seconds', audioData.duration.toString());
            
            // Send to backend
            const response = await fetch(`${this.apiBase}/api/v1/sessions/upload`, {
                method: 'POST',
                credentials: 'include',
                body: formData
            });
            
            if (response.ok) {
                const result = await response.json();
                this.addMessage('user', `🎤 Voice recording (${this.formatDuration(audioData.duration)})`);
                this.addMessage('assistant', 'Thank you for sharing your thoughts. I\'m processing your reflection and will generate insights soon.');
                console.log('Audio processed successfully:', result);
            } else {
                throw new Error(`Server error: ${response.status}`);
            }
            
        } catch (error) {
            console.error('Error processing audio:', error);
            this.showError('Failed to process recording. Please try again.');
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