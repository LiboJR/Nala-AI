"""
DOVE ↔ Wealth OS Integration

Connects the DOVE Market Intelligence orchestrator to the Wealth OS employee backend.
Allows DOVE to:
- Route queries about portfolio/trading to wealth OS
- Include wealth OS data in market analysis
- Coordinate multi-agent decisions with wealth OS
- Share market signals between systems

Integration in DOVE:
1. In ai/orchestrator.py, add: from wealth_os_dove_integration import wealth_os_router
2. In orchestrator.handle(): if should_consult_wealth_os: wealth_os_data = wealth_os_router.query(text)
3. Pass wealth_os_data to agent synthesis for richer context
"""

import logging
import re
from typing import Dict, Optional, List, Any, Tuple
from enum import Enum

from unified_wealth_os_client import (
    WealthOSClient,
    WealthOSConnectionError,
    WealthOSStatus
)

logger = logging.getLogger(__name__)


class QueryType(Enum):
    """Types of queries that DOVE might route to Wealth OS."""
    PORTFOLIO_STATUS = "portfolio_status"
    TRADING_ANALYSIS = "trading_analysis"
    OPPORTUNITY_SCAN = "opportunity_scan"
    CONTENT_STATUS = "content_status"
    RISK_CHECK = "risk_check"
    GENERAL = "general"


class WealthOSRouter:
    """
    Routes DOVE queries to Wealth OS backend.
    Enriches market intelligence with wealth OS operational data.
    """

    def __init__(self, base_url: str = "http://localhost:8000"):
        """
        Initialize DOVE ↔ Wealth OS router.
        
        Args:
            base_url: Wealth OS backend URL
        """
        self.client = WealthOSClient(base_url=base_url)
        self._query_keywords = {
            QueryType.PORTFOLIO_STATUS: ["portfolio", "holdings", "positions", "account", "balance"],
            QueryType.TRADING_ANALYSIS: ["trade", "signal", "entry", "exit", "buy", "sell", "execution"],
            QueryType.OPPORTUNITY_SCAN: ["opportunity", "channel", "content", "ideas", "niche"],
            QueryType.CONTENT_STATUS: ["content", "script", "video", "publish", "upload", "youtube"],
            QueryType.RISK_CHECK: ["risk", "limit", "exposure", "margin", "drawdown", "kill switch"],
        }

    def classify_query(self, text: str) -> QueryType:
        """
        Determine what type of query this is.
        
        Args:
            text: User query text
            
        Returns:
            QueryType enum value
        """
        text_lower = text.lower()
        
        for qtype, keywords in self._query_keywords.items():
            if any(kw in text_lower for kw in keywords):
                return qtype
        
        return QueryType.GENERAL

    def should_route_to_wealth_os(self, text: str) -> bool:
        """
        Determine if this query should be routed to Wealth OS.
        
        Args:
            text: User query text
            
        Returns:
            True if Wealth OS has relevant data for this query
        """
        qtype = self.classify_query(text)
        return qtype != QueryType.GENERAL

    def query(self, text: str) -> Optional[Dict[str, Any]]:
        """
        Route a DOVE query to Wealth OS and get enriched context.
        
        Args:
            text: User query or agent question
            
        Returns:
            Dict with wealth OS context, or None if offline
        """
        if not self.should_route_to_wealth_os(text):
            return None
        
        qtype = self.classify_query(text)
        
        try:
            if qtype == QueryType.PORTFOLIO_STATUS:
                return self._portfolio_query()
            elif qtype == QueryType.TRADING_ANALYSIS:
                return self._trading_query()
            elif qtype == QueryType.OPPORTUNITY_SCAN:
                return self._opportunity_query()
            elif qtype == QueryType.CONTENT_STATUS:
                return self._content_query()
            elif qtype == QueryType.RISK_CHECK:
                return self._risk_query()
            else:
                return self._general_status()
        
        except WealthOSConnectionError as e:
            logger.warning(f"Wealth OS offline: {e}")
            return None

    # -------- Query handlers --------

    def _portfolio_query(self) -> Dict[str, Any]:
        """Get portfolio/account status from Wealth OS."""
        status = self.client.get_status()
        
        return {
            "type": "portfolio_status",
            "ai_model": status.ai_model,
            "ai_enabled": status.ai_enabled,
            "last_cycle": status.last_cycle_time,
            "recent_activity": [
                {"dept": e["dept"], "msg": e["msg"]}
                for e in status.log_tail[-10:]
            ]
        }

    def _trading_query(self) -> Dict[str, Any]:
        """Get trading signals and recent trades."""
        status = self.client.get_status()
        
        # Filter log for trading entries
        trading_events = [
            e for e in status.log_tail if e.get("dept") == "trading"
        ]
        
        return {
            "type": "trading_analysis",
            "kill_switch_engaged": status.kill_switch_engaged,
            "recent_trades": trading_events[-5:],
            "pending_approvals": [
                {
                    "id": a.approval_id,
                    "dept": a.dept,
                    "action": a.action,
                    "created": a.created_at
                }
                for a in status.pending_approvals
                if a.dept == "trading"
            ]
        }

    def _opportunity_query(self) -> Dict[str, Any]:
        """Get opportunity research from Wealth OS."""
        status = self.client.get_status()
        
        # Filter log for opportunity entries
        opp_events = [
            e for e in status.log_tail if e.get("dept") == "opportunity"
        ]
        
        return {
            "type": "opportunity_scan",
            "recent_opportunities": opp_events[-3:],
            "research_active": len(opp_events) > 0
        }

    def _content_query(self) -> Dict[str, Any]:
        """Get content generation status."""
        status = self.client.get_status()
        
        # Filter log for content entries
        content_events = [
            e for e in status.log_tail if e.get("dept") == "content"
        ]
        
        pending_content_approvals = [
            {
                "id": a.approval_id,
                "description": a.description,
                "created": a.created_at
            }
            for a in status.pending_approvals
            if a.dept == "content"
        ]
        
        return {
            "type": "content_status",
            "recent_content": content_events[-3:],
            "pending_publishing": len(pending_content_approvals),
            "pending_approvals": pending_content_approvals
        }

    def _risk_query(self) -> Dict[str, Any]:
        """Get risk status and kill switch state."""
        status = self.client.get_status()
        
        return {
            "type": "risk_check",
            "kill_switch_engaged": status.kill_switch_engaged,
            "ai_enabled": status.ai_enabled,
            "recent_risk_events": [
                e for e in status.log_tail
                if "kill switch" in e.get("msg", "").lower()
                or "risk" in e.get("msg", "").lower()
            ]
        }

    def _general_status(self) -> Dict[str, Any]:
        """Get general Wealth OS status."""
        status = self.client.get_status()
        
        return {
            "type": "general_status",
            "ai_provider": status.ai_provider,
            "ai_model": status.ai_model,
            "ai_enabled": status.ai_enabled,
            "kill_switch_engaged": status.kill_switch_engaged,
            "pending_approvals_count": len(status.pending_approvals),
            "last_cycle": status.last_cycle_time,
            "recent_log": status.log_tail[-5:]
        }

    # -------- Orchestrator integration helpers --------

    def enrich_agent_context(self, agent_dept: str) -> Optional[Dict[str, Any]]:
        """
        Get context enrichment for a specific DOVE agent.
        
        Called before agent.handle() to give agents wealth OS context.
        
        Args:
            agent_dept: Department (e.g., "trading", "content", "research")
            
        Returns:
            Enrichment dict for agent, or None if offline
        """
        try:
            status = self.client.get_status()
            
            # Filter log for this department
            dept_events = [
                e for e in status.log_tail if e.get("dept") == agent_dept
            ]
            
            # Get pending approvals for this department
            dept_approvals = [
                a for a in status.pending_approvals if a.dept == agent_dept
            ]
            
            return {
                "wealth_os": {
                    "department": agent_dept,
                    "recent_activity": dept_events[-3:],
                    "pending_approvals": [
                        {
                            "id": a.approval_id,
                            "description": a.description
                        }
                        for a in dept_approvals
                    ],
                    "kill_switch_engaged": status.kill_switch_engaged,
                    "ai_model_in_use": status.ai_model
                }
            }
        
        except WealthOSConnectionError:
            return None

    def approve_from_orchestrator(self, approval_id: str, agent: str) -> bool:
        """
        Approve an action from orchestrator consensus.
        
        Called when orchestrator consensus decides to approve an action
        that came from Wealth OS.
        
        Args:
            approval_id: ID of approval from wealth OS
            agent: Name of DOVE agent making the decision
            
        Returns:
            True if approval succeeded
        """
        try:
            self.client.approve(approval_id, decided_by=f"DOVE_{agent}")
            logger.info(f"DOVE orchestrator approved {approval_id} via {agent}")
            return True
        except WealthOSConnectionError as e:
            logger.error(f"Failed to approve {approval_id}: {e}")
            return False

    # -------- Monitoring --------

    def is_connected(self) -> bool:
        """Check if Wealth OS is reachable."""
        return self.client.is_ready()

    def get_status_summary(self) -> str:
        """Get human-readable status of Wealth OS for logging."""
        return self.client.health_check()


# ---- Module-level instance for DOVE use ----
wealth_os_router = WealthOSRouter()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    router = WealthOSRouter()
    
    print("DOVE ↔ Wealth OS Router Test\n")
    
    # Test query routing
    test_queries = [
        "What is my current portfolio balance?",
        "Generate a trading signal for AAPL",
        "Find new video opportunities in the tech space",
        "Check content publishing status",
        "Is my risk exposure within limits?",
    ]
    
    for query in test_queries:
        print(f"Query: {query}")
        print(f"Type: {router.classify_query(query).name}")
        print(f"Route to Wealth OS: {router.should_route_to_wealth_os(query)}")
        
        result = router.query(query)
        if result:
            print(f"Context: {result['type']}")
        else:
            print("Context: (offline)")
        print()
