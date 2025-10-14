# Smriti - AI-Powered Emotional and Cognitive Journaling Assistant

## Overview
Smriti is an AI-powered journaling assistant designed to help users understand their emotional and cognitive patterns through graph-based analysis. It captures voice or text journal entries, extracts meaningful thoughts and emotions, builds a knowledge graph of connected insights, and generates personalized reflections. The project aims to provide an immersive, emotionally resonant "emotional sanctuary" experience, fostering self-awareness and mental well-being.

## User Preferences
Preferred communication style: Simple, everyday language.

## System Architecture

### UI/UX Decisions
- **Design Philosophy**: Cardless, immersive gradient experience with a "calm sky" visual language. Focus on emotional intimacy and a professional aesthetic.
- **Color Palette**: Serene sky-inspired colors (soft sky blue, gentle cloud blue, slate blue, misty teal accents).
- **Typography**: Clean, professional typography with optimized line spacing and text justification for readability.
- **Interactive Elements**: Professional Tailwind CSS buttons with subtle active states, floating voice/text entry buttons, streamlined navigation.
- **Mobile Responsiveness**: Designed for optimal mobile user experience with touch-friendly interactions and consistent layout across devices.
- **Onboarding Experience**: UPDATED (October 2025) - Value-focused landing page with 5 horizontally scrollable cards communicating user benefits instead of features. Cards flow: (1) Your Emotional Sanctuary, (2) A Companion Who Remembers, (3) Turn Thoughts Into Insights, (4) Grow With Awareness, (5) Personalized Self-Care. Features calm sky gradients, progress dot indicators, and Google sign-in anchored at bottom. Designed for mobile-first swipe interactions.
- **Authentication Flow**: Single, clean Google-only entry point anchored at bottom of onboarding flow for zero cognitive load and maximum emotional comfort.

### Technical Implementations
- **Journal Entry**: Dual-mode functionality allowing seamless switching between voice recording and text typing.
- **Multilingual Support**: Comprehensive support for 25+ languages, including intelligent paragraph formatting based on semantic transitions, and language-specific reflection generation.
- **Conversation Tracking**: Comprehensive session-based tracking for "Ask Smriti" conversations, distinguishing user questions from AI responses.
- **Enhanced Conversational AI**: UPDATED (October 2025) - Ask Smriti conversation system redesigned with intelligent flow control, proactive continuity, and memory-aware responses. Addresses user feedback about over-probing, lack of guidance, and missing continuity across sessions.
- **Personal Context Recognition**: UPDATED (October 2025) - Entity extraction system now focuses exclusively on people and pet names from journal entries. Uses OpenAI GPT-4o with explicit exclusions for temporal words (days, months, festivals) and places. Includes server-side validation filtering non-person/pet categories for additional safety. Extracted entities enrich AI conversation context and enable personalized interactions.
- **Data Privacy**: Comprehensive encryption for nodes, sessions, and reflections at the database level, ensuring user data protection.
- **Authentication**: Robust JWT-based authentication system with access/refresh tokens, secure HTTP-only cookies, and automatic token refresh. Google OAuth integration for seamless signup.
- **Workflow**: All sessions created via Ask Smriti interface with unified processing flow. Conversation memory processor handles all session types and marks them as processed after creating memory anchors.
- **Auto-Processing System**: NEW (September 2025) - Automatic memory anchor processing triggered when users access Ask Smriti. Intelligently checks cache status and unprocessed session availability to minimize redundant processing. Features cache-first approach with 30-minute conversation timeouts and user feedback indicators during processing.
- **Weekly Insights Discovery**: NEW (September 2025) - Discover page featuring AI-generated weekly insights based on raw conversation and journal data. Eligibility requires ≥2 memory anchors per week (quality gate), but insights are generated from full decrypted sessions (journal entries + Ask Smriti conversations) for richer context. OpenAI GPT-4o processes complete conversational threads to identify patterns, growth themes, and emotional narratives. Includes token limit handling (100k tokens) with smart truncation for lengthy weeks.
- **Emotional Momentum Timeline**: NEW (September 2025) - Interactive bar chart visualization displaying users' emotional journey over the last 30 days. Aggregates memory anchor tags by week (Sunday-Saturday) to calculate emotion scores (-1.0 to +1.0) with positive/negative categorization. Features mobile-optimized tap/click tooltips, power-scaled bar heights for improved visibility of subtle emotional changes, and responsive design without horizontal scroll. Accessible via Discover page card.
- **Self-Care Nudges**: NEW (October 2025) - Weekly personalized self-care recommendations generated from 7-day memory anchor data (emotions, topics, insights) using OpenAI GPT-4o. Eligibility requires ≥2 memory anchors per week (matching Weekly Insights quality gate). Generates 3-5 actionable nudges with dynamic action buttons: "Start Journaling" (pre-fills Reflect page via URL parameters for journal prompts), "Mark Complete ✓" (for self-care activities), "Reflect on This" (for reflection questions). Runs weekly on Sundays at 12:05 PM GMT (5 minutes after Weekly Insights) to prevent scheduler overlap. Features encryption, JWT auth, and dedicated `/self-care-nudges` page with preview card on Discover page (positioned between Weekly Insights and Emotional Momentum). FIXED (October 2025): Simplified retrieval logic to always display the most recently created nudges, eliminating date matching complexity and ensuring nudges remain visible until new ones are generated.

### Feature Specifications
- **Data Processing Pipeline**:
    1.  **Session Management**: Captures and tracks voice/text entries.
    2.  **Node Extraction**: Uses OpenAI GPT-4 to extract atomic thought units (nodes) with emotional/cognitive context, categorized by theme, cognition type, and emotion. Includes deduplication.
    3.  **Embedding Generation**: Batch processes nodes to generate vector embeddings using `text-embedding-3-small` for enhanced multilingual performance and cost efficiency.
    4.  **Edge Creation**: OpenAI-free system using cosine similarity to create connections between nodes. Processes only nodes from the current session (1-6 per session) within a 14-day candidate window, requiring high similarity (0.84+) for meaningful connections.
    5.  **Chain-Linked Edge Processing**: Identifies and marks potential thought chains (A→B, B→C patterns) for optimized reflection generation.
    6.  **Reflection Generation**: Manual process, triggered by user. Iteratively selects edges to build valid chains (min. 3 nodes, max. 20, nodes ≤90 days old) using backward traversal from unidirectional edges. Uses GPT-4o to create empathetic reflections from these thought sequences.
    7.  **Memory Anchors**: UPDATED (September 2025) - Automatically processes both journal entries and Ask Smriti conversation sessions to create memory anchors using semantic chunking, GPT-4o-generated emotions/tags system, and insights. OpenAI GPT-4o now directly generates both emotions (stored as tags) and concrete topics (people, places, decisions, activities) for multi-dimensional context and improved personalization. Replaced previous keyword-matching tag system with AI-generated emotions for more accurate emotional state detection. Auto-triggered when users access Ask Smriti without cached memory contexts. Journal entries alone can now create memory anchors without requiring AI responses.

### Performance Optimizations

#### Memory Context Caching System (September 2025)
- **Cache Architecture**: Class-level memory cache shared across all AskSmritiService instances to prevent repeated database queries
- **Cache Lifecycle**: 30-minute timeout per conversation with automatic cleanup every 10 requests to prevent memory leaks
- **Cache Keys**: Format `{user_id}:{conversation_id}` for precise conversation-specific memory retrieval
- **Performance Impact**: 90%+ reduction in database queries during Ask Smriti conversations

#### Enhanced Conversational AI System (October 2025)
- **Structured Memory Context**: Hybrid memory architecture with recent detail (7 days) + aggregated long-term patterns (8-90 days)
  - Recent Context section: Last 7 days of journal entries with timestamps and unresolved topics
  - Important People & Topics: User entities extracted from journaling
  - Recent Emotional Patterns: Memory anchors from last 7 days
  - Long-term Patterns: Aggregated emotion trends from older memory anchors
- **Conversation State Detection**: Python-based analysis (no OpenAI calls, ~5-10ms) detecting consecutive questions (3+) to prevent over-probing
- **Proactive Greetings**: Detects greeting messages and references most recent unresolved topic from last 7 days instead of generic "Hey there"
- **Natural Conversation Flow**: UPDATED (October 2025) - Comprehensive prompt refinements to create more natural, less interrogative conversations
  - **Base Personality Redesign**: Removed "ask direct questions" directive; now defaults to listening and reflecting (statements, observations, reflections) with questions used sparingly
  - **Few-Shot Learning**: Added concrete good vs bad conversation examples showing proper pacing (statements before questions) and handling of short user responses
  - **Gradual Guidance System**: Replaced hard-stop warnings with tiered contextual nudges (💡 tips at 2 questions, ⚠️ warnings at 3+ questions) for natural flow without derailing conversation
  - **Self-Check Mechanism**: Explicit prompt instruction for AI to check if last 2 responses ended with question marks before responding
  - **Practical Guidelines**: Clear examples of preferred responses (reflections, observations, gentle suggestions) vs interrogative patterns to avoid
  - **Performance Impact**: Prompt-only solution with no computational overhead; maintains natural conversation rhythm while preventing over-questioning
- **Conversation Flow Rules**: System prompt enhanced with intent detection (venting vs casual vs advice-seeking), depth management (limits consecutive questions), topic switching guidance, and proactive suggestion mechanisms
- **Performance Impact**: ~100ms additional latency (recent session query + state detection), maintaining responsive conversation experience

#### Auto-Processing System (September 2025)
- **Trigger Logic**: Memory anchor processing is triggered in exactly 3 scenarios to prevent premature processing of ongoing conversations
- **Valid Triggers**:
  1. **Reflect page load** - Initial memory context setup when accessing the journal
  2. **Tab switching to conversation mode** - Ensures memory context is ready for Ask Smriti interactions  
  3. **30-minute cache timeout** - Background processing for completed conversations only
- **Cache Timeout Processing**: Automatically triggers memory anchor processing when cache expires (30-minute timeout) to ensure weekly insights have fresh data
- **Conditions**: Processing triggered when (1) no cached memory contexts exist AND (2) user has unprocessed sessions (journal entries or conversations), OR when cache expires
- **Background Processing**: Cache timeout triggers run in background threads to avoid blocking user interactions
- **Bug Fix (September 2025)**: Removed erroneous 4th trigger that was processing ongoing conversations on every chat message, preventing premature memory anchor creation and session marking
- **API Endpoints**: 
  - `/api/conversation-memory/check-processing-needed/{user_id}` - Status checking
  - `/api/conversation-memory/auto-process/{user_id}` - Conditional processing trigger
- **Frontend Integration**: JavaScript-based auto-trigger with user feedback indicators (loading spinner, success/error states)
- **User Experience**: Seamless background processing with visual feedback during memory anchor creation

### System Design Choices
- **Backend Framework**: FastAPI with Jinja2 templating, using a Flask proxy wrapper for WSGI compatibility (legacy, in deprecation).
- **API Design**: RESTful API with versioned endpoints (`/api/v1/`).
- **Deployment**: Gunicorn WSGI server.
- **Database Schema**: Core tables include `users`, `user_profile`, `sessions`, `nodes`, `edges`, `reflections`, `memory_anchors` (updated July 2025 with tags array and topics array for concrete real-world subjects), `weekly_insights` (added September 2025 for Discover page functionality with user activity eligibility and content encryption support), and `self_care_nudges` (added October 2025 for weekly personalized recommendations with theme/description/nudges array, encryption support, and weekly eligibility tracking).

## External Dependencies

### AI Services
- **OpenAI API**: Used for GPT-4 (text analysis), GPT-4o (reflection generation), and text-embedding-3-small (embedding generation).

### Database Systems
- **PostgreSQL**: Primary relational database.
- **Neo4j**: Graph database (configured but not yet fully implemented for advanced relationship analysis).

### Infrastructure
- **Replit**: Primary hosting and development environment.
- **CDN**: Tailwind CSS CDN for utility-first styling.