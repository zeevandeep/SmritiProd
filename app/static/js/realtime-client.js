/**
 * OpenAI Realtime API WebSocket Client for Conversation Mode
 * Handles real-time voice conversations with ~320ms latency
 */

class RealtimeClient {
    constructor() {
        this.ws = null;
        this.audioContext = null;
        this.mediaRecorder = null;
        this.audioQueue = [];
        this.isPlaying = false;
        this.conversationId = null;
        this.isConnected = false;
        this.isResponding = false;  // Track if AI is generating a response
        this.onStatusChange = null;  // Callback for status updates
        this.onTranscript = null;  // Callback for transcript updates
        this.audioProcessor = null;  // For PCM16 audio capture
        this.micStream = null;  // Microphone stream
        this.nextPlayTime = 0;  // Scheduled audio playback time
        
        // Response queueing for proper display order
        this.waitingForUserTranscript = false;  // Wait for user transcript before showing AI response
        this.queuedAudioDeltas = [];  // Audio deltas to play after user transcript
        this.queuedTextDeltas = [];  // Text deltas to display after user transcript
        this.queueTimeoutId = null;  // Timeout to release queue if transcription never arrives
    }

    /**
     * Initialize audio context and connect to WebSocket
     */
    async initialize(conversationId = null) {
        try {
            // Create audio context
            this.audioContext = new (window.AudioContext || window.webkitAudioContext)({
                sampleRate: 24000  // 24kHz for Realtime API
            });

            this.conversationId = conversationId;

            // Get JWT token from cookies
            const token = this.getAuthToken();
            if (!token) {
                throw new Error('No authentication token found');
            }

            // Build WebSocket URL
            const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
            const host = window.location.host;
            let wsUrl = `${protocol}//${host}/api/v1/realtime/realtime-voice?token=${token}`;
            
            if (conversationId) {
                wsUrl += `&conversation_id=${conversationId}`;
            }

            // Connect to WebSocket
            this.ws = new WebSocket(wsUrl);
            
            this.ws.onopen = () => {
                console.log('✅ Connected to Realtime API');
                this.isConnected = true;
                if (this.onStatusChange) {
                    this.onStatusChange('connected');
                }
            };

            this.ws.onmessage = async (event) => {
                const data = JSON.parse(event.data);
                await this.handleServerMessage(data);
            };

            this.ws.onerror = (error) => {
                console.error('❌ WebSocket error:', error);
                if (this.onStatusChange) {
                    this.onStatusChange('error', error);
                }
            };

            this.ws.onclose = () => {
                console.log('🔌 Disconnected from Realtime API');
                this.isConnected = false;
                if (this.onStatusChange) {
                    this.onStatusChange('disconnected');
                }
            };

            // Wait for connection
            await this.waitForConnection();
            
            return true;
        } catch (error) {
            console.error('Failed to initialize Realtime client:', error);
            return false;
        }
    }

    /**
     * Get authentication token from server-provided auth context
     */
    getAuthToken() {
        // Get token from window.smritiAuth (set by server for HTTP-only cookie security)
        if (window.smritiAuth && window.smritiAuth.token) {
            return window.smritiAuth.token;
        }
        
        console.error('No authentication token available for Realtime API');
        return null;
    }

    /**
     * Wait for WebSocket connection to be established
     */
    waitForConnection() {
        return new Promise((resolve, reject) => {
            const timeout = setTimeout(() => {
                reject(new Error('Connection timeout'));
            }, 10000);

            const checkConnection = setInterval(() => {
                if (this.ws && this.ws.readyState === WebSocket.OPEN) {
                    clearTimeout(timeout);
                    clearInterval(checkConnection);
                    resolve();
                }
            }, 100);
        });
    }

    /**
     * Start recording and streaming audio to Realtime API
     * Uses Web Audio API to capture raw PCM16 audio at 24kHz
     */
    async startRecording() {
        try {
            if (!this.isConnected) {
                throw new Error('Not connected to Realtime API');
            }

            // Get microphone access
            this.micStream = await navigator.mediaDevices.getUserMedia({ 
                audio: {
                    channelCount: 1,
                    sampleRate: 24000,
                    echoCancellation: true,
                    noiseSuppression: true
                }
            });

            // Create audio source from microphone
            const source = this.audioContext.createMediaStreamSource(this.micStream);
            
            // Create ScriptProcessorNode for raw PCM capture (4096 buffer size = ~170ms at 24kHz)
            this.audioProcessor = this.audioContext.createScriptProcessor(4096, 1, 1);
            
            let chunkCount = 0;
            this.audioProcessor.onaudioprocess = (e) => {
                if (!this.isConnected) return;
                
                // Get raw Float32 PCM samples
                const inputData = e.inputBuffer.getChannelData(0);
                
                // Convert Float32 to Int16 (PCM16)
                const pcm16 = new Int16Array(inputData.length);
                for (let i = 0; i < inputData.length; i++) {
                    // Clamp and convert to 16-bit integer
                    const s = Math.max(-1, Math.min(1, inputData[i]));
                    pcm16[i] = s < 0 ? s * 0x8000 : s * 0x7FFF;
                }
                
                // Convert to base64 and send
                const base64Audio = this.arrayBufferToBase64(pcm16.buffer);
                this.sendAudioChunk(base64Audio);
                
                // Log every 10th chunk (about once per second)
                chunkCount++;
                if (chunkCount % 10 === 0) {
                    console.log(`📡 Sent ${chunkCount} audio chunks (${base64Audio.length} bytes each)`);
                }
            };

            // Connect audio pipeline
            source.connect(this.audioProcessor);
            this.audioProcessor.connect(this.audioContext.destination);
            
            if (this.onStatusChange) {
                this.onStatusChange('recording');
            }

            console.log('🎤 Recording started (PCM16 24kHz)');
            return true;
        } catch (error) {
            console.error('Failed to start recording:', error);
            return false;
        }
    }

    /**
     * Stop recording (only called when ending entire conversation)
     */
    stopRecording() {
        if (this.audioProcessor) {
            // Disconnect and cleanup audio pipeline
            this.audioProcessor.disconnect();
            this.audioProcessor = null;
        }
        
        if (this.micStream) {
            // Stop all audio tracks
            this.micStream.getTracks().forEach(track => track.stop());
            this.micStream = null;
        }

        console.log('🛑 Recording stopped (conversation ended)');
    }

    /**
     * Convert ArrayBuffer to base64
     */
    arrayBufferToBase64(buffer) {
        let binary = '';
        const bytes = new Uint8Array(buffer);
        for (let i = 0; i < bytes.byteLength; i++) {
            binary += String.fromCharCode(bytes[i]);
        }
        return btoa(binary);
    }

    /**
     * Convert blob to base64
     */
    async blobToBase64(blob) {
        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onloadend = () => {
                const base64 = reader.result.split(',')[1];
                resolve(base64);
            };
            reader.onerror = reject;
            reader.readAsDataURL(blob);
        });
    }

    /**
     * Send audio chunk to server
     */
    sendAudioChunk(base64Audio) {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
            this.ws.send(JSON.stringify({
                type: 'input_audio',
                audio: base64Audio
            }));
        }
    }

    /**
     * Handle messages from server
     */
    async handleServerMessage(data) {
        const eventType = data.type;

        switch (eventType) {
            case 'session.ready':
                console.log('✅ Session ready');
                if (data.conversation_id) {
                    this.conversationId = data.conversation_id;
                }
                break;

            case 'response.created':
                // AI started generating a response
                this.isResponding = true;
                // Set flag to wait for user transcription before showing AI response
                this.waitingForUserTranscript = true;
                this.queuedAudioDeltas = [];
                this.queuedTextDeltas = [];
                
                // Safety timeout: release queue after 5s if transcription never arrives
                this.queueTimeoutId = setTimeout(() => {
                    if (this.waitingForUserTranscript) {
                        console.warn('⏰ Timeout waiting for user transcription, releasing queue');
                        this.releaseQueuedResponse();
                    }
                }, 5000);
                
                console.log('🤖 AI response started (waiting for user transcript)');
                break;

            case 'response.audio.delta':
                // Received audio chunk from AI
                if (data.delta) {
                    if (this.waitingForUserTranscript) {
                        // Queue audio until user transcription is displayed
                        this.queuedAudioDeltas.push(data.delta);
                    } else {
                        // Play immediately if user transcript already shown
                        await this.playAudioDelta(data.delta);
                    }
                } else {
                    console.error('❌ No delta in response.audio.delta:', data);
                }
                break;

            case 'response.audio.done':
                console.log('🔊 Audio response complete');
                this.isResponding = false;
                
                // Give transcription 1 more second to arrive before fallback
                // (Transcription often arrives 500-800ms after audio completes)
                if (this.waitingForUserTranscript) {
                    console.log('⏳ Waiting 1s for user transcription to arrive...');
                    setTimeout(async () => {
                        if (this.waitingForUserTranscript) {
                            console.warn('⚠️ User transcription still not arrived after 1s, releasing queued response');
                            await this.releaseQueuedResponse();
                        }
                    }, 1000);
                }
                
                if (this.onStatusChange) {
                    this.onStatusChange('response_complete');
                }
                break;

            case 'conversation.item.input_audio_transcription.completed':
                // User's speech was transcribed
                const userTranscript = data.transcript;
                console.log('📝 User said:', userTranscript);
                
                // Display user message first
                if (this.onTranscript) {
                    this.onTranscript(userTranscript, 'user');
                }
                
                // Now release queued AI response
                await this.releaseQueuedResponse();
                break;

            case 'response.audio_transcript.delta':
                // AI's response transcript (streaming)
                if (this.waitingForUserTranscript) {
                    // Queue text until user transcription is displayed
                    this.queuedTextDeltas.push(data.delta);
                } else {
                    // Display immediately if user transcript already shown
                    if (this.onTranscript) {
                        this.onTranscript(data.delta, 'assistant', true);
                    }
                }
                break;

            case 'response.done':
                // Final fallback: response fully complete
                // Give transcription 1 more second to arrive before fallback
                if (this.waitingForUserTranscript) {
                    console.log('⏳ Response done, waiting 1s for user transcription...');
                    setTimeout(async () => {
                        if (this.waitingForUserTranscript) {
                            console.warn('⚠️ User transcription still not arrived after response.done, releasing queue');
                            await this.releaseQueuedResponse();
                        }
                    }, 1000);
                }
                break;

            case 'error':
                console.error('❌ Realtime API error:', data);
                if (this.onStatusChange) {
                    this.onStatusChange('error', data);
                }
                break;

            default:
                // console.log('Realtime event:', eventType, data);
                break;
        }
    }

    /**
     * Play audio delta from AI response
     */
    async playAudioDelta(base64Audio) {
        // Decode base64 to ArrayBuffer
        const audioData = atob(base64Audio);
        const arrayBuffer = new Uint8Array(audioData.length);
        for (let i = 0; i < audioData.length; i++) {
            arrayBuffer[i] = audioData.charCodeAt(i);
        }

        // Convert PCM16 to AudioBuffer and play
        await this.playPCM16(arrayBuffer.buffer);
    }

    /**
     * Play PCM16 audio buffer
     */
    async playPCM16(arrayBuffer) {
        // Convert Int16 PCM to Float32 for Web Audio API
        const pcm16 = new Int16Array(arrayBuffer);
        const float32 = new Float32Array(pcm16.length);
        
        for (let i = 0; i < pcm16.length; i++) {
            float32[i] = pcm16[i] / 32768.0;  // Convert to -1.0 to 1.0 range
        }

        // Create audio buffer
        const audioBuffer = this.audioContext.createBuffer(
            1,  // mono
            float32.length,
            24000  // sample rate
        );
        
        audioBuffer.getChannelData(0).set(float32);

        // Queue for playback
        this.audioQueue.push(audioBuffer);
        
        if (!this.isPlaying) {
            this.playNextInQueue();
        }
    }

    /**
     * Play next audio buffer in queue with proper scheduling
     */
    playNextInQueue() {
        if (this.audioQueue.length === 0) {
            this.isPlaying = false;
            this.nextPlayTime = 0;  // Reset for next response
            return;
        }

        this.isPlaying = true;
        const audioBuffer = this.audioQueue.shift();

        const source = this.audioContext.createBufferSource();
        source.buffer = audioBuffer;
        source.connect(this.audioContext.destination);
        
        // Schedule playback to maintain consistent timing
        const currentTime = this.audioContext.currentTime;
        
        // If nextPlayTime is in the past or not set, start immediately
        if (this.nextPlayTime < currentTime) {
            this.nextPlayTime = currentTime;
        }
        
        source.start(this.nextPlayTime);
        
        // Schedule next chunk after this one finishes
        this.nextPlayTime += audioBuffer.duration;
        
        source.onended = () => {
            this.playNextInQueue();
        };
    }

    /**
     * Release queued AI response after user transcription is displayed
     */
    async releaseQueuedResponse() {
        console.log(`📤 Releasing queued response: ${this.queuedAudioDeltas.length} audio chunks, ${this.queuedTextDeltas.length} text deltas`);
        
        // Clear the waiting flag
        this.waitingForUserTranscript = false;
        
        // Clear safety timeout
        if (this.queueTimeoutId) {
            clearTimeout(this.queueTimeoutId);
            this.queueTimeoutId = null;
        }
        
        // Play all queued audio deltas
        for (const audioDelta of this.queuedAudioDeltas) {
            await this.playAudioDelta(audioDelta);
        }
        
        // Display all queued text deltas
        for (const textDelta of this.queuedTextDeltas) {
            if (this.onTranscript) {
                this.onTranscript(textDelta, 'assistant', true);
            }
        }
        
        // Clear queues
        this.queuedAudioDeltas = [];
        this.queuedTextDeltas = [];
    }

    /**
     * Disconnect and cleanup
     */
    disconnect() {
        if (this.mediaRecorder && this.mediaRecorder.state !== 'inactive') {
            this.stopRecording();
        }

        if (this.ws) {
            this.ws.close();
            this.ws = null;
        }

        if (this.audioContext) {
            this.audioContext.close();
            this.audioContext = null;
        }

        this.audioQueue = [];
        this.isPlaying = false;
        this.isConnected = false;
    }
}

// Export for use in other modules
window.RealtimeClient = RealtimeClient;
