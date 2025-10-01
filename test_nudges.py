"""
Temporary test script to generate Self-Care Nudges for the current user.
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from uuid import UUID

# Set PYTHONPATH to include app directory
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'app'))

from db.database import get_db
from services.self_care_nudges_service import SelfCareNudgesService

def test_generate_nudges():
    """Generate self-care nudges for the current user."""
    
    # Get current user ID from environment or use test user
    user_id_str = "e5a533dd-f075-4d74-883b-28b2cde814c9"  # User from logs
    user_id = UUID(user_id_str)
    
    print(f"\n{'='*60}")
    print(f"Testing Self-Care Nudges Generation")
    print(f"User ID: {user_id}")
    print(f"{'='*60}\n")
    
    # Get database session
    db = next(get_db())
    service = SelfCareNudgesService(db)
    
    try:
        # Step 1: Get week start
        print("Step 1: Getting current week start...")
        week_start = service.get_week_start_date()
        print(f"  Week start (Monday): {week_start.strftime('%Y-%m-%d')}")
        
        # Step 2: Check eligibility
        print("\nStep 2: Checking eligibility...")
        eligibility = service.check_memory_anchor_eligibility(user_id, week_start)
        print(f"  Eligible: {eligibility['eligible']}")
        print(f"  Memory anchors found: {eligibility['memory_anchor_count']}")
        print(f"  Minimum required: {eligibility['minimum_required']}")
        print(f"  Week range: {eligibility['week_start'].strftime('%Y-%m-%d')} to {eligibility['week_end'].strftime('%Y-%m-%d')}")
        
        if not eligibility['eligible']:
            print("\n❌ User is not eligible for self-care nudges")
            print(f"   Reason: Only {eligibility['memory_anchor_count']} memory anchors (need {eligibility['minimum_required']})")
            return
        
        # Step 3: Check if nudges already exist
        print("\nStep 3: Checking if nudges already exist...")
        nudges_exist = service.nudges_exist_for_week(user_id, week_start)
        if nudges_exist:
            print("  ⚠️  Nudges already exist for this week - fetching existing nudges")
            existing = service.get_current_week_nudges(user_id)
            if existing:
                print(f"\n✅ Existing nudges found!")
                print(f"\nTheme: {existing['weekly_theme']}")
                print(f"\nNudges ({len(existing['nudges'])}):")
                for i, nudge in enumerate(existing['nudges'], 1):
                    # Debug: show full structure first
                    print(f"\n  Nudge {i} structure: {nudge}")
                    
                    # Handle different possible nudge structures
                    nudge_text = nudge.get('text') or nudge.get('nudge') or str(nudge)
                    nudge_type = nudge.get('type', 'unknown')
                    nudge_action = nudge.get('action', '')
                    
                    print(f"  {i}. {nudge_text}")
                    print(f"     Type: {nudge_type}")
                    if nudge_action:
                        print(f"     Action: {nudge_action}")
                print(f"\nCreated: {existing['created_at'].strftime('%Y-%m-%d %H:%M:%S')}")
            return
        
        print("  ✓ No existing nudges for this week")
        
        # Step 4: Generate nudges
        print("\nStep 4: Generating self-care nudges...")
        nudges_result = service.generate_nudges_for_week(user_id, week_start)
        
        if nudges_result:
            print(f"\n✅ Successfully generated self-care nudges!")
            print(f"\nTheme: {nudges_result['weekly_theme']}")
            print(f"\nNudges ({len(nudges_result['nudges'])}):")
            for i, nudge in enumerate(nudges_result['nudges'], 1):
                # Handle different possible nudge structures
                nudge_text = nudge.get('text') or nudge.get('nudge') or str(nudge)
                nudge_type = nudge.get('type', 'unknown')
                nudge_action = nudge.get('action', '')
                
                print(f"\n  {i}. {nudge_text}")
                print(f"     Type: {nudge_type}")
                if nudge_action:
                    print(f"     Action: {nudge_action}")
                
                # Show full structure for debugging
                print(f"     Debug: {nudge}")
            
            # Step 5: Store nudges
            print("\nStep 5: Storing nudges in database...")
            service.store_nudges(user_id, week_start, nudges_result['nudges'], nudges_result['weekly_theme'])
            print("  ✓ Nudges stored successfully!")
            
            # Step 6: Verify retrieval
            print("\nStep 6: Verifying stored nudges...")
            retrieved = service.get_current_week_nudges(user_id)
            if retrieved:
                print(f"  ✓ Successfully retrieved stored nudges!")
                print(f"  Theme: {retrieved['weekly_theme']}")
                print(f"  Nudges count: {len(retrieved['nudges'])}")
        else:
            print("\n❌ Failed to generate nudges")
        
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()
    
    print(f"\n{'='*60}\n")

if __name__ == "__main__":
    test_generate_nudges()
