# Smriti - AI-Powered Emotional and Cognitive Journaling Assistant

## Overview
Smriti is an AI-powered journaling assistant designed to help users understand their emotional and cognitive patterns through graph-based analysis. It captures voice or text journal entries, extracts meaningful thoughts and emotions, builds a knowledge graph of connected insights, and generates personalized reflections. The project aims to provide an immersive, emotionally resonant "emotional sanctuary" experience, fostering self-awareness and mental well-being.

## User Preferences
Preferred communication style: Simple, everyday language.

## System Architecture

### UI/UX Decisions
- **Design Philosophy**: Cardless, immersive gradient experience with a "calm sky" visual language, focusing on emotional intimacy and a professional aesthetic.
- **Color Palette**: Serene sky-inspired colors (soft sky blue, gentle cloud blue, slate blue, misty teal accents).
- **Typography**: Clean, professional typography with optimized readability.
- **Interactive Elements**: Professional Tailwind CSS buttons, floating voice/text entry buttons, streamlined navigation.
- **Mobile Responsiveness**: Designed for optimal mobile user experience.
- **Onboarding Experience**: Value-focused landing page with 5 horizontally scrollable cards communicating user benefits, featuring calm sky gradients, progress dot indicators, and Google sign-in.
- **Authentication Flow**: Single, clean Google-only entry point anchored at the bottom of the onboarding flow.

### Technical Implementations
- **Journal Entry**: Dual-mode functionality for voice recording and text typing with unified mode handling for both Enter key and send button interactions, ensuring consistent behavior across desktop and mobile platforms.
- **Multilingual Support**: Comprehensive support for 25+ languages, including intelligent paragraph formatting and language-specific reflection generation.
- **Conversation Tracking**: Session-based tracking for "Ask Smriti" conversations, distinguishing user questions from AI responses.
- **Enhanced Conversational AI**: Redesigned "Ask Smriti" with intelligent flow control, proactive continuity, and memory-aware responses, addressing over-probing and continuity issues.
- **Personal Context Recognition**: Entity extraction focuses exclusively on people and pet names from journal entries using OpenAI GPT-4o, with explicit exclusions for temporal words and places, and server-side validation.
- **Data Privacy**: Comprehensive encryption for nodes, sessions, and reflections at the database level.
- **Authentication**: Robust JWT-based authentication with access/refresh tokens, secure HTTP-only cookies, and Google OAuth integration.
- **Workflow**: All sessions created via "Ask Smriti" interface with unified processing flow.
- **Auto-Processing System**: Automatic memory anchor processing triggered when users access "Ask Smriti," intelligently checking cache status and unprocessed session availability.
- **Weekly Insights Discovery**: AI-generated weekly insights based on raw conversation and journal data, requiring ≥2 memory anchors per week and processed by OpenAI GPT-4o from full decrypted sessions.
- **Emotional Momentum Timeline**: Interactive bar chart visualization displaying users' emotional journey over the last 30 days, aggregating memory anchor tags by week to calculate emotion scores.
- **Self-Care Nudges**: Weekly personalized self-care recommendations generated from 7-day memory anchor data using OpenAI GPT-4o, with dynamic action buttons.
- **Push Notifications**: Firebase Cloud Messaging integration for web/PWA and Android platforms, delivering notifications for weekly insights (Sundays at 12 PM GMT), self-care nudges, entity reviews, and daily journal reminders, with comprehensive permission management UI in settings.
- **Voice Response Optimization**: Streaming text-to-speech with Server-Sent Events for progressive sentence-by-sentence audio playback using Web Audio API for multi-turn autoplay compatibility. VoicePlaybackService maintains persistent AudioContext across conversation turns, initialized during user gesture to satisfy browser autoplay policies. Immediate source.stop() support for interruptible playback. VAD silence detection tuned to 1.8s timeout for natural conversation pauses.
- **Audio Quality Control**: Real-time RMS validation prevents uploading silent/garbage audio before transcription. System tracks per-frame RMS statistics during recording (avgRMS, peak, frames below threshold), validates against platform-specific thresholds (mobile: 0.012, desktop: 0.015), and provides immediate user feedback with automatic retry capability. Backend layer includes Whisper API optimization (temperature=0, anti-hallucination prompts) and post-transcription quality filtering.

### Feature Specifications
- **Data Processing Pipeline**:
    1.  **Session Management**: Captures and tracks voice/text entries.
    2.  **Node Extraction**: Uses OpenAI GPT-4 to extract atomic thought units (nodes) with emotional/cognitive context, categorized by theme, cognition type, and emotion, including deduplication.
    3.  **Embedding Generation**: Batch processes nodes to generate vector embeddings using `text-embedding-3-small`.
    4.  **Edge Creation**: OpenAI-free system using cosine similarity to create connections between nodes from the current session within a 14-day candidate window.
    5.  **Chain-Linked Edge Processing**: Identifies and marks potential thought chains for optimized reflection generation.
    6.  **Reflection Generation**: Manual process, triggered by user. Selects edges to build valid chains (min. 3 nodes, max. 20, nodes ≤90 days old) using backward traversal from unidirectional edges, and GPT-4o to create empathetic reflections.
    7.  **Memory Anchors**: Automatically processes journal entries and "Ask Smriti" conversation sessions using semantic chunking and GPT-4o-generated emotions/tags system for multi-dimensional context and personalization.

### System Design Choices
- **Backend Framework**: FastAPI with Jinja2 templating, using a Flask proxy wrapper.
- **API Design**: RESTful API with versioned endpoints (`/api/v1/`).
- **Deployment**: Gunicorn WSGI server.
- **Database Schema**: Core tables include `users`, `user_profile`, `sessions`, `nodes`, `edges`, `reflections`, `memory_anchors` (with tags and topics arrays), `weekly_insights`, and `self_care_nudges`.

## External Dependencies

### AI Services
- **OpenAI API**: Used for GPT-4, GPT-4o, and `text-embedding-3-small`.

### Database Systems
- **PostgreSQL**: Primary relational database.
- **Neo4j**: Graph database (configured).

### Infrastructure
- **Replit**: Primary hosting and development environment.
- **CDN**: Tailwind CSS CDN.