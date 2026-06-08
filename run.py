#!/usr/bin/env python3
"""
Driving School Sync Service
Bidirectional sync between ERPNext Driving School and Odoo Test Module
"""

import logging
import sys
from sync_service import SyncService
from config import SYNC_CONFIG

import utils.transport
import utils.session
# Setup logging
logging.basicConfig(
    level=getattr(logging, SYNC_CONFIG.get("log_level", "INFO")),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def main():
    """Run a single sync pass"""
    service = SyncService()
    try:
        service.run_once()
        logger.info("Sync completed successfully.")
        sys.exit(0)
    except Exception as e:
        logger.exception("Sync failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
