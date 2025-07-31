"""
Add is_user_entry column to sessions table for Ask Smriti conversations
"""

import os
import sys
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

def upgrade():
    """Add is_user_entry boolean column to sessions table"""
    try:
        # Get database URL from environment
        database_url = os.environ.get('DATABASE_URL')
        if not database_url:
            raise Exception("DATABASE_URL environment variable not found")
        
        # Create engine and execute migration
        engine = create_engine(database_url)
        
        with engine.connect() as conn:
            # Add the new column with default value
            conn.execute(text("""
                ALTER TABLE sessions 
                ADD COLUMN IF NOT EXISTS is_user_entry BOOLEAN 
                NOT NULL DEFAULT true
            """))
            conn.commit()
        
        print("✓ Added is_user_entry column to sessions table")
        print("✓ Set default value to true for existing journal sessions")
        
    except Exception as e:
        print(f"✗ Error adding is_user_entry column: {e}")
        raise

def downgrade():
    """Remove is_user_entry column from sessions table"""
    try:
        database_url = os.environ.get('DATABASE_URL')
        if not database_url:
            raise Exception("DATABASE_URL environment variable not found")
        
        engine = create_engine(database_url)
        
        with engine.connect() as conn:
            conn.execute(text("ALTER TABLE sessions DROP COLUMN IF EXISTS is_user_entry"))
            conn.commit()
        
        print("✓ Removed is_user_entry column from sessions table")
        
    except Exception as e:
        print(f"✗ Error removing is_user_entry column: {e}")
        raise

if __name__ == "__main__":
    # Run the migration
    upgrade()