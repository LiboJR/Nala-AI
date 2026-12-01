"""
NALA ↔ Wealth OS Integration

Connects the NALA voice/UI agent system to the Wealth OS employee backend.
Allows NALA to:
- Check portfolio status
- Trigger trading/content/opportunity cycles
- Approve or reject pending actions
- Display wealth OS events in the HUD
- Voice-command the wealth OS operations

Integration points in Mark-XXXIX:
1. Add to NALALive.__init__: self.wealth_os = WealthOSIntegration()
2. Add to command handlers: if "wealth" in text: return self.wealth_os.handle_command(text)
3. Add to status updates: wealth_stats = self.wealth_os.get_display_status()
"""

import logging
from typing import Dict, Optional, List, Any
import threading
from datetime import datetime

from unified_wealth_os_client import (
    WealthOSClient,
    WealthOSConnectionError,
    ApprovalRequest,
    WealthOSStatus
)

logger = logging.getLogger(__name__)


class WealthOSIntegration:
    """
    NALA integration layer for Wealth OS.
    Thread-safe wrapper that handles voice commands, display updates, and approvals.
    """

    def __init__(self, base_url: str = "http://localhost:8000"):
        """
        Initialize NALA ↔ Wealth OS integration.
        
        Args:
            base_url: Wealth OS backend URL
        """
        self.client = WealthOSClient(base_url=base_url)
        self._lock = threading.RLock()
        self._last_status: Optional[WealthOSStatus] = None
        self._last_update_time: Optional[datetime] = None

    def handle_command(self, text: str) -> str:
        """
        Process voice/text commands for wealth operations.
        
        Supported commands:
        - "wealth status" → Display wealth OS status
        - "wealth cycle" → Run full employee cycle
        - "wealth approvals" → Show pending approvals
        - "wealth approve {id}" → Approve action
        - "wealth reject {id}" → Reject action
        - "wealth kill switch" → Emergency stop trading
        - "wealth reset kill switch" → Resume trading
        
        Args:
            text: Command text from NALA voice input
            
        Returns:
            Response text for voice/display
        """
        text_lower = text.lower().strip()
        
        if not text_lower.startswith("wealth"):
            return ""
        
        try:
            if "status" in text_lower:
                return self._cmd_status()
            elif "cycle" in text_lower:
                return self._cmd_run_cycle()
            elif "approval" in text_lower:
                return self._cmd_approvals()
            elif "approve" in text_lower:
                return self._cmd_approve(text)
            elif "reject" in text_lower:
                return self._cmd_reject(text)
            elif "kill switch" in text_lower or "emergency stop" in text_lower:
                if "reset" in text_lower:
                    return self._cmd_reset_kill_switch()
                else:
                    return self._cmd_engage_kill_switch()
            else:
                return "Wealth OS command not recognized. Try: status, cycle, approvals, approve, reject, kill switch"
        
        except WealthOSConnectionError as e:
            return f"Wealth OS is offline: {e}"
        except Exception as e:
            logger.exception("Error handling wealth command")
            return f"Wealth OS error: {e}"

    # -------- Command handlers --------

    def _cmd_status(self) -> str:
        """Display wealth OS status."""
        return self.client.health_check()

    def _cmd_run_cycle(self) -> str:
        """Run one full employee cycle."""
        result = self.client.run_cycle()
        return f"Wealth OS cycle started. {len(result.get('log_tail', []))} recent events."

    def _cmd_approvals(self) -> str:
        """Show pending approvals."""
        pending = self.client.get_pending_approvals()
        if not pending:
            return "No pending approvals."
        
        msg = f"Pending approvals ({len(pending)}):\n"
        for i, approval in enumerate(pending[:5], 1):
            msg += f"{i}. {approval.dept}: {approval.description}\n"
        
        if len(pending) > 5:
            msg += f"... and {len(pending) - 5} more"
        
        return msg.strip()

    def _cmd_approve(self, text: str) -> str:
        """Approve an action (extract ID from text)."""
        # Simple extraction: "wealth approve 12345" → ID: 12345
        parts = text.split()
        approval_id = None
        
        for part in parts:
            if part.isalnum() or "-" in part:
                approval_id = part
                break
        
        if not approval_id:
            return "Approval ID not found in command"
        
        try:
            result = self.client.approve(approval_id, decided_by="NALA")
            return f"✓ Approved {approval_id}"
        except WealthOSConnectionError:
            return f"✗ Could not approve {approval_id} (not found or offline)"

    def _cmd_reject(self, text: str) -> str:
        """Reject an action."""
        parts = text.split()
        approval_id = None
        
        for part in parts:
            if part.isalnum() or "-" in part:
                approval_id = part
                break
        
        if not approval_id:
            return "Approval ID not found in command"
        
        try:
            result = self.client.reject(approval_id, decided_by="NALA")
            return f"✓ Rejected {approval_id}"
        except WealthOSConnectionError:
            return f"✗ Could not reject {approval_id} (not found or offline)"

    def _cmd_engage_kill_switch(self) -> str:
        """Engage emergency stop."""
        self.client.engage_kill_switch()
        return "🔴 KILL SWITCH ENGAGED - All trading stopped immediately"

    def _cmd_reset_kill_switch(self) -> str:
        """Reset kill switch to resume trading."""
        self.client.reset_kill_switch(authorized_by="NALA")
        return "✓ Kill switch reset - Trading operations resuming"

    # -------- Display/HUD integration --------

    def get_display_status(self, max_log_lines: int = 3) -> Dict[str, Any]:
        """
        Get wealth OS status formatted for NALA HUD display.
        
        Args:
            max_log_lines: Max log entries to include
            
        Returns:
            Dict with status, pending approvals, recent activity for display
        """
        try:
            with self._lock:
                status = self.client.get_status()
                self._last_status = status
                self._last_update_time = datetime.now()
        except WealthOSConnectionError:
            return {
                "status": "OFFLINE",
                "message": "Wealth OS backend unreachable",
                "connected": False
            }
        
        pending_count = len(status.pending_approvals)
        kill_status = "🔴 STOPPED" if status.kill_switch_engaged else "✓ ACTIVE"
        
        return {
            "connected": True,
            "ai_status": "✓" if status.ai_enabled else "✗",
            "ai_model": status.ai_model,
            "kill_switch": kill_status,
            "pending_approvals": pending_count,
            "recent_activity": [
                f"[{entry['dept']}] {entry['msg'][:60]}"
                for entry in status.log_tail[-max_log_lines:]
            ],
            "full_status_text": self.client.health_check(),
            "last_updated": self._last_update_time
        }

    def get_trading_status_voice(self) -> str:
        """Get brief voice-friendly trading status."""
        try:
            status = self.client.get_status()
            if status.kill_switch_engaged:
                return "Kill switch is active. All trading is stopped."
            
            pending = len(status.pending_approvals)
            if pending > 0:
                return f"{pending} approval needed"
            
            return "Trading active and monitoring markets"
        except WealthOSConnectionError:
            return "Wealth OS is offline"

    # -------- Async cycle runner (for background operation) --------

    def start_background_cycle(self, interval_seconds: int = 300) -> threading.Thread:
        """
        Start a background thread that runs wealth OS cycles on a schedule.
        
        Args:
            interval_seconds: How often to run cycles (default 5 minutes)
            
        Returns:
            Thread object (already started)
        """
        def cycle_loop():
            while True:
                try:
                    logger.info("Starting Wealth OS background cycle")
                    self.client.run_cycle()
                except WealthOSConnectionError as e:
                    logger.error(f"Background cycle failed: {e}")
                except Exception as e:
                    logger.exception("Unexpected error in background cycle")
                
                # Sleep but allow interruption
                threading.Event().wait(interval_seconds)
        
        thread = threading.Thread(target=cycle_loop, daemon=True, name="wealth-os-cycle")
        thread.start()
        logger.info(f"Wealth OS background cycle started (interval: {interval_seconds}s)")
        return thread


# -------- Usage example for NALA integration --------

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    
    # In your NALA main.py:
    # self.wealth_os = WealthOSIntegration()
    
    integration = WealthOSIntegration()
    
    print("NALA ↔ Wealth OS Integration Test\n")
    
    # Test command routing
    commands = [
        "wealth status",
        "wealth run cycle",
        "wealth show approvals",
        "wealth kill switch",
    ]
    
    for cmd in commands:
        response = integration.handle_command(cmd)
        print(f"Command: {cmd}")
        print(f"Response: {response}\n")
    
    # Test display status
    print("HUD Status:")
    hud_status = integration.get_display_status()
    print(hud_status)
