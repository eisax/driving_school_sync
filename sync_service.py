# sync_service.py
"""
Driving School Sync Service - Main Service Module
Bidirectional sync between ERPNext and Odoo
"""

import time
import signal
import sys
import schedule
from datetime import datetime
from sync_engine import SyncEngine
from logger import logger
from config import SYNC_CONFIG


class SyncService:
    """Main sync service runner"""
    
    def __init__(self):
        self.running = True
        self.engine = SyncEngine()
        self.setup_signal_handlers()
        self.sync_count = 0
    
    def setup_signal_handlers(self):
        """Handle graceful shutdown"""
        signal.signal(signal.SIGINT, self.shutdown)
        signal.signal(signal.SIGTERM, self.shutdown)
    
    def shutdown(self, signum, frame):
        """Graceful shutdown"""
        logger.info("Received shutdown signal, stopping service...")
        self.running = False
    
    def run_sync(self):
        """Execute a full sync cycle"""
        self.sync_count += 1
        logger.info("=" * 60)
        logger.info(f"SYNC CYCLE #{self.sync_count} - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info("=" * 60)
        
        results = {}
        
        # Sync each entity type
        for entity_type in SYNC_CONFIG["entities"]:
            logger.info(f"\n--- Syncing {entity_type.upper()} ---")
            
            try:
                if entity_type == "student":
                    result = self.engine.sync_all_students()
                    results["students"] = result
                    
                elif entity_type == "exam":
                    result = self.engine.sync_all_exams()
                    results["exams"] = result
                    
                elif entity_type == "question":
                    result = self.engine.sync_all_questions()
                    results["questions"] = result
                    
                elif entity_type == "attempt":
                    result = self.engine.sync_all_attempts()
                    results["attempts"] = result
                    
            except Exception as e:
                logger.error(f"Failed to sync {entity_type}: {str(e)}")
                results[entity_type] = {"error": str(e)}
        
        # Log summary
        logger.info("\n" + "=" * 60)
        logger.info("SYNC SUMMARY")
        logger.info("=" * 60)
        for entity, result in results.items():
            if isinstance(result, dict):
                if "error" in result:
                    logger.info(f"  {entity}: ERROR - {result['error']}")
                elif "success_count" in result:
                    logger.info(f"  {entity}: {result.get('success_count', 0)}/{result.get('total', 0)} synced")
                else:
                    logger.info(f"  {entity}: Completed")
        
        logger.info("=" * 60)
        return results
    
    def run_once(self):
        """Run sync once and exit"""
        logger.info("Running single sync pass...")
        self.run_sync()
        logger.info("Sync completed. Exiting.")
        return True
    
    def run_continuous(self):
        """Run sync continuously on schedule"""
        interval = SYNC_CONFIG.get("sync_interval_seconds", 60)
        logger.info(f"Starting continuous sync service (interval: {interval} seconds)")
        
        # Run immediately on start
        self.run_sync()
        
        # Schedule regular sync
        schedule.every(interval).seconds.do(self.run_sync)
        
        logger.info(f"Sync service is running. Will sync every {interval} seconds. Press Ctrl+C to stop.")
        
        while self.running:
            schedule.run_pending()
            time.sleep(1)
        
        logger.info(f"Sync service stopped after {self.sync_count} sync cycles")
    
    def run_realtime(self):
        """Run in realtime mode - monitors changes continuously"""
        logger.info("Starting realtime sync mode - monitoring for changes...")
        
        # Track last known states
        last_states = {}
        
        while self.running:
            try:
                # Check for new/modified records
                # This is a simplified version - you can expand with webhooks
                self.run_sync()
                
                # Wait before checking again
                time.sleep(SYNC_CONFIG.get("sync_interval_seconds", 60))
                
            except KeyboardInterrupt:
                self.shutdown(None, None)
                break
            except Exception as e:
                logger.error(f"Realtime sync error: {str(e)}")
                time.sleep(10)  # Wait before retry


def main():
    """Main entry point"""
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Driving School Sync Service - ERPNext ↔ Odoo",
        epilog="Examples:\n"
               "  python sync_service.py --mode once\n"
               "  python sync_service.py --mode continuous\n"
               "  python sync_service.py --entity student\n"
               "  python sync_service.py --help"
    )
    
    parser.add_argument(
        "--mode", 
        choices=["once", "continuous", "realtime"], 
        default="continuous",
        help="Run mode: once (single sync), continuous (scheduled), realtime (monitor changes)"
    )
    
    parser.add_argument(
        "--entity", 
        type=str, 
        choices=["student", "exam", "question"],
        help="Sync only specific entity type"
    )
    
    parser.add_argument(
        "--interval", 
        type=int, 
        help="Override sync interval in seconds"
    )
    
    args = parser.parse_args()
    
    # Override config if needed
    if args.entity:
        SYNC_CONFIG["entities"] = [args.entity]
        logger.info(f"Syncing only: {args.entity}")
    
    if args.interval:
        SYNC_CONFIG["sync_interval_seconds"] = args.interval
        logger.info(f"Sync interval set to: {args.interval} seconds")
    
    # Create and run service
    service = SyncService()
    
    if args.mode == "once":
        success = service.run_once()
        sys.exit(0 if success else 1)
    elif args.mode == "realtime":
        service.run_realtime()
    else:
        service.run_continuous()


if __name__ == "__main__":
    main()