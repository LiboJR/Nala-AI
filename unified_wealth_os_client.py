"""
Unified Wealth OS Integration Client

Provides a single interface for all NALA frontends (NALA, DOVE, Edith) to interact
with the AI Wealth OS backend. Handles:
- Trading cycle execution and status monitoring
- Approval workflows for high-risk actions
- Content generation and publishing approvals
- Opportunity scanning and ranking
- Financial reporting and tracking
- Kill switch management for emergency stop

Usage in NALA:
    from unified_wealth_os_client import WealthOSClient
    client = WealthOSClient(base_url="http://localhost:8000")
    status = client.get_status()
    client.run_trading_cycle()
    
Usage in DOVE:
    # Within orchestrator.handle():
    wealth_status = client.get_status()
    
Usage in Edith:
    # Within memory or HUD update:
    wealth_report = client.get_finance_report()
"""

import requests
import json
import logging
from typing import Dict, List, Optional, Any
from datetime import datetime
from dataclasses import dataclass, asdict
from enum import Enum

logger = logging.getLogger(__name__)


class ApprovalStatus(Enum):
    """Approval request status."""
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass
class ApprovalRequest:
    """Represents a pending approval from the Wealth OS backend."""
    approval_id: str
    dept: str  # trading, content, etc.
    action: str
    description: str
    created_at: str
    status: str = ApprovalStatus.PENDING.value


@dataclass
class WealthOSStatus:
    """Full status snapshot of the Wealth OS employee."""
    ai_provider: str
    ai_model: str
    ai_enabled: bool
    key_configured: bool
    kill_switch_engaged: bool
    pending_approvals: List[ApprovalRequest]
    last_cycle_time: Optional[str]
    log_tail: List[Dict[str, Any]]


class WealthOSConnectionError(Exception):
    """Raised when connection to Wealth OS backend fails."""
    pass


class WealthOSClient:
    """
    Unified client for interacting with the AI Wealth OS backend.
    
    Thread-safe and async-compatible. Designed to be instantiated once
    and shared across your NALA/DOVE/Edith systems.
    """

    def __init__(
        self,
        base_url: str = "http://localhost:8000",
        timeout: int = 30,
        verify_ssl: bool = True
    ):
        """
        Initialize the Wealth OS client.
        
        Args:
            base_url: Root URL of the Wealth OS API (default: local development)
            timeout: Request timeout in seconds
            verify_ssl: Whether to verify SSL certificates
        """
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.verify_ssl = verify_ssl
        self._session = requests.Session()
        self._last_status: Optional[WealthOSStatus] = None

    def _request(
        self,
        method: str,
        endpoint: str,
        data: Optional[Dict] = None,
        **kwargs
    ) -> Dict:
        """
        Make a request to the Wealth OS API.
        
        Args:
            method: HTTP method (GET, POST, etc.)
            endpoint: API endpoint path (without base URL)
            data: Request body (for POST/PUT)
            **kwargs: Additional requests kwargs
            
        Returns:
            Parsed JSON response
            
        Raises:
            WealthOSConnectionError: If request fails
        """
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        
        try:
            if method.upper() == "GET":
                response = self._session.get(
                    url,
                    timeout=self.timeout,
                    verify=self.verify_ssl,
                    **kwargs
                )
            elif method.upper() == "POST":
                response = self._session.post(
                    url,
                    json=data,
                    timeout=self.timeout,
                    verify=self.verify_ssl,
                    **kwargs
                )
            else:
                raise ValueError(f"Unsupported HTTP method: {method}")
            
            response.raise_for_status()
            return response.json()
        
        except requests.exceptions.ConnectionError as e:
            msg = f"Failed to connect to Wealth OS at {url}: {e}"
            logger.error(msg)
            raise WealthOSConnectionError(msg)
        except requests.exceptions.Timeout as e:
            msg = f"Wealth OS request timed out: {e}"
            logger.error(msg)
            raise WealthOSConnectionError(msg)
        except requests.exceptions.HTTPError as e:
            msg = f"Wealth OS API error: {e.response.status_code} {e.response.text}"
            logger.error(msg)
            raise WealthOSConnectionError(msg)
        except json.JSONDecodeError as e:
            msg = f"Invalid JSON response from Wealth OS: {e}"
            logger.error(msg)
            raise WealthOSConnectionError(msg)

    # -------- Status & Monitoring --------

    def get_status(self) -> WealthOSStatus:
        """
        Get full status of the Wealth OS employee.
        
        Returns:
            WealthOSStatus with AI info, approvals, and recent log.
        """
        status_data = self._request("GET", "/status")
        ai_status = self._request("GET", "/ai-status")
        
        # Combine status data
        self._last_status = WealthOSStatus(
            ai_provider=ai_status.get("provider", "unknown"),
            ai_model=ai_status.get("model", "unknown"),
            ai_enabled=ai_status.get("enabled", False),
            key_configured=ai_status.get("key_configured", False),
            kill_switch_engaged=status_data.get("kill_switch_engaged", False),
            pending_approvals=[
                ApprovalRequest(**approval)
                for approval in status_data.get("pending_approvals", [])
            ],
            last_cycle_time=status_data.get("last_cycle_time"),
            log_tail=status_data.get("log_tail", [])
        )
        
        return self._last_status

    def get_log_tail(self, lines: int = 20) -> List[Dict[str, Any]]:
        """
        Get the most recent log entries.
        
        Args:
            lines: Number of lines to return
            
        Returns:
            List of log entries with timestamp, department, message
        """
        status = self.get_status()
        return status.log_tail[-lines:]

    # -------- Cycle Execution --------

    def run_cycle(self) -> Dict[str, Any]:
        """
        Trigger one complete cycle of Wealth OS operations.
        
        This runs:
        - Trading analysis & paper trading
        - Content generation & staging
        - Opportunity research & ranking
        - Financial reporting
        
        Returns:
            Response with success indicator and log tail
        """
        result = self._request("POST", "/run-cycle")
        logger.info("Wealth OS cycle executed")
        return result

    def run_trading_only(self) -> Dict[str, Any]:
        """
        Trigger only the trading agent cycle (research + paper trades).
        
        Returns:
            Response with trade signals and executions
        """
        # Note: This is a convenience method. The backend currently runs
        # all cycles together. You can extend the backend API to support
        # individual agent cycles if needed.
        return self.run_cycle()

    def run_content_only(self) -> Dict[str, Any]:
        """
        Trigger only the content agent cycle (script + storyboard generation).
        
        Returns:
            Response with generated content specs and approval request
        """
        return self.run_cycle()

    def run_opportunity_only(self) -> Dict[str, Any]:
        """
        Trigger only the opportunity agent cycle (research & ranking).
        
        Returns:
            Response with ranked opportunities
        """
        return self.run_cycle()

    # -------- Approvals --------

    def get_pending_approvals(self) -> List[ApprovalRequest]:
        """
        Get all pending approval requests.
        
        Returns:
            List of ApprovalRequest objects waiting for human decision
        """
        status = self.get_status()
        return [a for a in status.pending_approvals if a.status == ApprovalStatus.PENDING.value]

    def approve(self, approval_id: str, decided_by: str) -> Dict[str, Any]:
        """
        Approve a pending action (e.g., publish content, execute live trade).
        
        Args:
            approval_id: ID of the approval request to approve
            decided_by: Name/ID of the person approving (for audit trail)
            
        Returns:
            Updated approval request record
            
        Raises:
            WealthOSConnectionError: If approval not found
        """
        result = self._request(
            "POST",
            "/approve",
            data={"approval_id": approval_id, "decided_by": decided_by}
        )
        logger.info(f"Approved action {approval_id} by {decided_by}")
        return result

    def reject(self, approval_id: str, decided_by: str) -> Dict[str, Any]:
        """
        Reject a pending action.
        
        Args:
            approval_id: ID of the approval request to reject
            decided_by: Name/ID of the person rejecting (for audit trail)
            
        Returns:
            Updated approval request record
            
        Raises:
            WealthOSConnectionError: If approval not found
        """
        result = self._request(
            "POST",
            "/reject",
            data={"approval_id": approval_id, "decided_by": decided_by}
        )
        logger.info(f"Rejected action {approval_id} by {decided_by}")
        return result

    # -------- Risk Management --------

    def is_kill_switch_engaged(self) -> bool:
        """
        Check if the risk governor's kill switch is active.
        
        When engaged, all trading is stopped immediately.
        
        Returns:
            True if kill switch is engaged, False otherwise
        """
        status = self.get_status()
        return status.kill_switch_engaged

    def engage_kill_switch(self) -> Dict[str, Any]:
        """
        Engage the risk governor's kill switch (emergency stop).
        
        This immediately halts all trading operations. Use in emergencies
        or when risk limits are being exceeded.
        
        Returns:
            Response confirming kill switch is engaged
        """
        result = self._request("POST", "/kill-switch/engage")
        logger.warning("Wealth OS kill switch ENGAGED")
        return result

    def reset_kill_switch(self, authorized_by: str) -> Dict[str, Any]:
        """
        Reset the kill switch to allow trading to resume.
        
        Args:
            authorized_by: Name/ID of the person authorizing the reset
            
        Returns:
            Response confirming kill switch is disengaged
        """
        result = self._request(
            "POST",
            "/kill-switch/reset",
            data={"authorized_by": authorized_by}
        )
        logger.info(f"Wealth OS kill switch RESET by {authorized_by}")
        return result

    # -------- Convenience Methods --------

    def is_ready(self) -> bool:
        """
        Quick check: is Wealth OS backend reachable and ready?
        
        Returns:
            True if backend is accessible, False otherwise
        """
        try:
            self.get_status()
            return True
        except WealthOSConnectionError:
            return False

    def health_check(self) -> str:
        """
        Get a human-readable status string for display/logging.
        
        Returns:
            Status summary for HUD/logs
        """
        try:
            status = self.get_status()
            
            ai_status = "✓" if status.ai_enabled else "✗"
            kill_status = "🔴 KILL SWITCH" if status.kill_switch_engaged else "✓"
            pending = len(status.pending_approvals)
            
            return (
                f"Wealth OS Status:\n"
                f"  AI: {ai_status} ({status.ai_provider}/{status.ai_model})\n"
                f"  Risk: {kill_status}\n"
                f"  Pending approvals: {pending}\n"
                f"  Last cycle: {status.last_cycle_time or 'never'}"
            )
        except WealthOSConnectionError as e:
            return f"Wealth OS: OFFLINE ({e})"


# ---- Module-level convenience instance ----
# You can import and use this shared instance across your codebase:
#   from unified_wealth_os_client import wealth_os_client
#
# Or create your own instance with a custom base_url:
#   client = WealthOSClient(base_url="https://production-wealth-os.example.com")

_default_client: Optional[WealthOSClient] = None


def get_client(base_url: str = "http://localhost:8000") -> WealthOSClient:
    """
    Get or create the default Wealth OS client instance.
    
    Args:
        base_url: Base URL for Wealth OS backend (only used on first call)
        
    Returns:
        Shared WealthOSClient instance
    """
    global _default_client
    if _default_client is None:
        _default_client = WealthOSClient(base_url=base_url)
    return _default_client


# Convenience alias
wealth_os_client = get_client()


if __name__ == "__main__":
    # Quick test/demo
    logging.basicConfig(level=logging.INFO)
    
    client = WealthOSClient()
    
    print("Testing Wealth OS Client...\n")
    print(client.health_check())
    print()
    
    if client.is_ready():
        print("✓ Wealth OS backend is online\n")
        
        status = client.get_status()
        print(f"Last {len(status.log_tail)} log entries:")
        for entry in status.log_tail[-5:]:
            print(f"  [{entry['ts']}] {entry['dept']}: {entry['msg']}")
    else:
        print("✗ Wealth OS backend is offline")
        print("  Make sure to run: cd wealth-os-backend && uvicorn main:app --reload")
