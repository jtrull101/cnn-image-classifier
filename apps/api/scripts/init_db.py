#!/usr/bin/env python3
"""Initialize the database using Alembic migrations.

This script can be used to manually initialize the database or as part of deployment automation.
It's safe to run multiple times - Alembic will only apply migrations that haven't been run yet.
"""

import logging
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

# Add parent directory to path so we can import from img_classifier_api
sys.path.insert(0, str(Path(__file__).parent.parent))

if __name__ == "__main__":
    from img_classifier_api.database import init_db

    print("Initializing database with Alembic migrations...")
    try:
        init_db()
        print("✓ Database initialized successfully!")
        print("  Database location: apps/api/data/predictions.db")

        # Show current version
        try:
            from alembic.config import Config

            from alembic import command

            alembic_cfg = Config(str(Path(__file__).parent.parent / "alembic.ini"))
            print("\nCurrent migration version:")
            command.current(alembic_cfg, verbose=True)
        except Exception:
            # The version printout is informational; initialization already succeeded.
            logger.warning("Could not read the migration version", exc_info=True)

    except Exception as e:
        logger.exception("Database initialization failed")
        print(f"✗ Failed to initialize database: {e}", file=sys.stderr)
        sys.exit(1)
