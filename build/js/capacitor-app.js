// Capacitor App Initialization
import { CapacitorConfig } from '@capacitor/cli';
import { registerPlugin } from '@capacitor/core';

// Platform detection and initialization
class SmritiCapacitorApp {
    constructor() {
        this.platform = this.detectPlatform();
        this.isNative = window.Capacitor?.isNativePlatform();
        this.init();
    }
    
    detectPlatform() {
        if (window.Capacitor) {
            return {
                isNative: window.Capacitor.isNativePlatform(),
                platform: window.Capacitor.getPlatform(),
                isIOS: window.Capacitor.getPlatform() === 'ios',
                isAndroid: window.Capacitor.getPlatform() === 'android',
                isWeb: window.Capacitor.getPlatform() === 'web'
            };
        }
        return {
            isNative: false,
            platform: 'web',
            isIOS: false,
            isAndroid: false,
            isWeb: true
        };
    }
    
    async init() {
        console.log('Smriti Capacitor App initialized on platform:', this.platform.platform);
        
        if (this.isNative) {
            await this.initNativeFeatures();
        }
        
        // Initialize PWA features
        this.initPWAFeatures();
    }
    
    async initNativeFeatures() {
        console.log('Initializing native features...');
        
        // Status bar configuration
        if (this.platform.isIOS || this.platform.isAndroid) {
            try {
                const { StatusBar } = await import('@capacitor/status-bar');
                await StatusBar.setStyle({ style: 'DEFAULT' });
                await StatusBar.setBackgroundColor({ color: '#4a5d6b' });
            } catch (error) {
                console.warn('StatusBar plugin not available:', error);
            }
        }
        
        // Keyboard configuration
        try {
            const { Keyboard } = await import('@capacitor/keyboard');
            Keyboard.addListener('keyboardWillShow', () => {
                document.body.classList.add('keyboard-open');
            });
            Keyboard.addListener('keyboardWillHide', () => {
                document.body.classList.remove('keyboard-open');
            });
        } catch (error) {
            console.warn('Keyboard plugin not available:', error);
        }
    }
    
    initPWAFeatures() {
        // Register service worker if not in native app
        if (!this.isNative && 'serviceWorker' in navigator) {
            navigator.serviceWorker.register('./sw.js')
                .then(registration => {
                    console.log('Service Worker registered:', registration);
                })
                .catch(error => {
                    console.log('Service Worker registration failed:', error);
                });
        }
    }
}

// Initialize app when DOM is ready
document.addEventListener('DOMContentLoaded', () => {
    window.smritiApp = new SmritiCapacitorApp();
});

export default SmritiCapacitorApp;