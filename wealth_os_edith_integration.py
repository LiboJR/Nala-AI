"""
Edith ↔ Wealth OS Integration

Connects the Edith research/memory orchestrator to the Wealth OS employee backend.
Allows Edith to:
- Track wealth OS operations in memory
- Integrate wealth metrics into research
- Monitor AI agent performance across systems
- Cross-correlate opportunities and risks

Integration in Edith:
1. In main.py or memory.py: from wealth_os_edith_integration import WealthOSMemory
2. Create: wealth_memory = WealthOSMemory(edith_memory_instance)
3. In background: wealth_memory.sync_periodically()
4. In memory queries: wealth_memory.get_wealth_context(topic)
"""

import logging
from typing import Dict, Optional, List, Any
from datetime import datetime, timedelta
import json
import threading

from unified_wealth_os_client import (
    WealthOSClient,
    WealthOSConnectionError,
    WealthOSStatus
)

logger = logging.getLogger(__name__)


class WealthOSMemory:
    """
    Edith integration: tracks and memorizes Wealth OS operations.
    
    Stores wealth OS state in Edith's memory system for:
    - Long-term trend analysis
    - Cross-correlation with research
    - AI agent performance tracking
    - Opportunity discovery
    """

    def __init__(self, edith_memory, base_url: str = "http://localhost:8000"):
        """
        Initialize Edith ↔ Wealth OS memory integration.
        
        Args:
            edith_memory: Reference to Edith's Memory instance
            base_url: Wealth OS backend URL
        """
        self.client = WealthOSClient(base_url=base_url)
        self.edith_memory = edith_memory
        self._lock = threading.RLock()
        self._last_sync: Optional[datetime] = None
        self._sync_thread: Optional[threading.Thread] = None

    def sync_status(self) -> bool:
        """
        Fetch latest Wealth OS status and store in Edith memory.
        
        Returns:
            True if sync succeeded, False if offline
        """
        try:
            status = self.client.get_status()
            
            with self._lock:
                # Store raw status
                self.edith_memory.store(
                    "wealth_os_latest_status",
                    {
                        "timestamp": datetime.utcnow().isoformat(),
                        "ai_enabled": status.ai_enabled,
                        "ai_model": status.ai_model,
                        "kill_switch_engaged": status.kill_switch_engaged,
                        "pending_approvals": len(status.pending_approvals),
                        "last_cycle": status.last_cycle_time,
                    }
                )
                
                # Store recent activity
                self.edith_memory.store(
                    "wealth_os_recent_activity",
                    [
                        {
                            "ts": e["ts"],
                            "dept": e["dept"],
                            "msg": e["msg"]
                        }
                        for e in status.log_tail[-20:]
                    ]
                )
                
                # Aggregate by department
                by_dept = {}
                for entry in status.log_tail:
                    dept = entry.get("dept", "unknown")
                    if dept not in by_dept:
                        by_dept[dept] = []
                    by_dept[dept].append(entry["msg"])
                
                for dept, msgs in by_dept.items():
                    self.edith_memory.store(
                        f"wealth_os_dept_{dept}",
                        {"count": len(msgs), "recent": msgs[-5:]}
                    )
                
                self._last_sync = datetime.utcnow()
            
            logger.info("Synced Wealth OS status to Edith memory")
            return True
        
        except WealthOSConnectionError as e:
            logger.warning(f"Wealth OS sync failed: {e}")
            return False

    def get_wealth_context(self, topic: str = "") -> Dict[str, Any]:
        """
        Get wealth OS context relevant to a research topic.
        
        Searches Edith's stored wealth OS data for entries related to the topic.
        
        Args:
            topic: Research topic to find wealth OS context for
            
        Returns:
            Dict with relevant wealth OS data
        """
        with self._lock:
            # Get latest status
            status = self.edith_memory.retrieve("wealth_os_latest_status") or {}
            activity = self.edith_memory.retrieve("wealth_os_recent_activity") or []
            
            # Filter activity by topic keywords if provided
            if topic:
                topic_lower = topic.lower()
                filtered_activity = [
                    e for e in activity
                    if topic_lower in e.get("msg", "").lower()
                    or topic_lower in e.get("dept", "").lower()
                ]
            else:
                filtered_activity = activity[-10:]
            
            return {
                "topic": topic,
                "status": status,
                "relevant_activity": filtered_activity,
                "sync_time": self._last_sync.isoformat() if self._last_sync else None
            }

    def get_opportunities_from_wealth_os(self) -> List[Dict[str, Any]]:
        """
        Extract opportunity leads from Wealth OS recent activity.
        
        Scans wealth OS logs for opportunity department activity and
        returns structured opportunity data for Edith's research system.
        
        Returns:
            List of opportunity objects with metadata
        """
        with self._lock:
            activity = self.edith_memory.retrieve("wealth_os_recent_activity") or []
            
            opp_data = self.edith_memory.retrieve("wealth_os_dept_opportunity") or {}
            
            opportunities = []
            for msg in opp_data.get("recent", []):
                # Parse opportunity messages for structured data
                # Example: "Found 5 opportunities, top: Tech YouTubers"
                if "found" in msg.lower():
                    opportunities.append({
                        "source": "wealth_os_opportunity_agent",
                        "description": msg,
                        "discovered_at": datetime.utcnow().isoformat()
                    })
            
            return opportunities

    def get_trading_signals(self) -> List[Dict[str, Any]]:
        """
        Extract trading signals from Wealth OS recent activity.
        
        Returns:
            List of recent trading activities/signals
        """
        with self._lock:
            trading_data = self.edith_memory.retrieve("wealth_os_dept_trading") or {}
            
            signals = []
            for msg in trading_data.get("recent", []):
                # Example: "AAPL: buy signal - momentum strength 85%"
                signals.append({
                    "source": "wealth_os_trading_agent",
                    "signal": msg,
                    "logged_at": datetime.utcnow().isoformat()
                })
            
            return signals

    def get_content_status(self) -> Dict[str, Any]:
        """
        Get content generation status from Wealth OS.
        
        Returns:
            Dict with recent content activity and pending approvals
        """
        with self._lock:
            content_data = self.edith_memory.retrieve("wealth_os_dept_content") or {}
            
            return {
                "recent_scripts": content_data.get("recent", []),
                "total_generated": content_data.get("count", 0),
                "source": "wealth_os_content_agent"
            }

    def get_finance_report(self) -> Dict[str, Any]:
        """
        Get finance tracking from Wealth OS.
        
        Returns:
            Financial metrics and performance data
        """
        with self._lock:
            finance_data = self.edith_memory.retrieve("wealth_os_dept_finance") or {}
            
            return {
                "recent_reports": finance_data.get("recent", []),
                "total_reports": finance_data.get("count", 0),
                "source": "wealth_os_finance_agent"
            }

    # -------- Periodic sync --------

    def start_sync_loop(self, interval_seconds: int = 60) -> threading.Thread:
        """
        Start a background thread that syncs Wealth OS status into Edith memory.
        
        Args:
            interval_seconds: How often to sync (default 1 minute)
            
        Returns:
            Thread object (already started)
        """
        def sync_loop():
            while True:
                try:
                    self.sync_status()
                except Exception as e:
                    logger.exception(f"Error in Wealth OS sync loop: {e}")
                
                # Sleep but allow interruption
                threading.Event().wait(interval_seconds)
        
        self._sync_thread = threading.Thread(
            target=sync_loop,
            daemon=True,
            name="edith-wealth-os-sync"
        )
        self._sync_thread.start()
        logger.info(f"Edith ↔ Wealth OS sync loop started (interval: {interval_seconds}s)")
        return self._sync_thread

    def stop_sync_loop(self) -> None:
        """Stop the background sync thread."""
        if self._sync_thread:
            # Note: daemon thread will stop when main thread exits
            logger.info("Edith ↔ Wealth OS sync loop will stop on main thread exit")

    # -------- Analysis & research integration --------

    def correlate_with_research(self, research_topic: str) -> Dict[str, Any]:
        """
        Correlate Wealth OS data with Edith research topic.
        
        Finds connections between wealth OS operations and current research
        to identify new opportunities or risks.
        
        Args:
            research_topic: Topic Edith is currently researching
            
        Returns:
            Correlation analysis with opportunities/risks
        """
        wealth_context = self.get_wealth_context(research_topic)
        
        return {
            "research_topic": research_topic,
            "wealth_os_context": wealth_context,
            "opportunities": self.get_opportunities_from_wealth_os(),
            "trading_signals": self.get_trading_signals(),
            "recommendations": self._generate_recommendations(research_topic, wealth_context)
        }

    def _generate_recommendations(self, topic: str, context: Dict) -> List[str]:
        """
        Generate recommendations based on wealth OS + research correlation.
        
        Args:
            topic: Research topic
            context: Wealth OS context for the topic
            
        Returns:
            List of actionable recommendations
        """
        recommendations = []
        
        # Example heuristics
        if context["status"].get("kill_switch_engaged"):
            recommendations.append(
                "Trading is currently halted - review risk management"
            )
        
        if context["status"].get("pending_approvals", 0) > 0:
            recommendations.append(
                f"Review {context['status']['pending_approvals']} pending approvals"
            )
        
        if context["relevant_activity"]:
            recommendations.append(
                f"Found {len(context['relevant_activity'])} recent activities relevant to '{topic}'"
            )
        
        return recommendations

    # -------- Status --------

    def is_connected(self) -> bool:
        """Check if Wealth OS is reachable."""
        return self.client.is_ready()

    def get_sync_status(self) -> str:
        """Get human-readable sync status."""
        if self._last_sync:
            age = datetime.utcnow() - self._last_sync
            return f"Last sync: {age.total_seconds():.0f}s ago"
        return "Never synced"


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    # Mock Edith memory for testing
    class MockMemory:
        def __init__(self):
            self.store_dict = {}
        
        def store(self, key, value):
            self.store_dict[key] = value
        
        def retrieve(self, key):
            return self.store_dict.get(key)
    
    edith_mem = MockMemory()
    wealth_memory = WealthOSMemory(edith_mem)
    
    print("Edith ↔ Wealth OS Integration Test\n")
    
    # Test sync
    if wealth_memory.sync_status():
        print("✓ Synced Wealth OS status\n")
        
        # Test queries
        context = wealth_memory.get_wealth_context("trading")
        print(f"Trading context: {context}\n")
        
        opps = wealth_memory.get_opportunities_from_wealth_os()
        print(f"Opportunities: {opps}\n")
        
        signals = wealth_memory.get_trading_signals()
        print(f"Signals: {signals}\n")
    else:
        print("✗ Failed to sync (Wealth OS offline)")
