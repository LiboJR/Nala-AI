# Unified Wealth OS Integration

**Connect all your AI agents (NALA, DOVE, Edith) to the AI Wealth OS backend in minutes.**

This integration layer provides three pre-built adapters so each frontend system can seamlessly interact with the AI Wealth OS employee without writing custom code.

---

## Quick Start

### 1. Start the Wealth OS Backend

```bash
cd wealth-os-backend
pip install -r requirements.txt
cp .env.example .env        # Add your API keys here
uvicorn main:app --reload   # Runs on http://localhost:8000
```

### 2. Choose Your Integration

Pick which NALA frontend you want to connect. You can use all three simultaneously.

---

## Integrations

### A. NALA Integration (`wealth_os_nala_integration.py`)

**For**: Voice commands, HUD display, real-time approval UI in Mark-XXXIX

**Key features**:
- Voice command handling ("wealth status", "wealth cycle", "wealth approve X")
- HUD display panel with wealth OS status
- Background cycle scheduler
- Kill switch management via voice

**Usage in Mark-XXXIX/main.py**:

```python
from wealth_os_nala_integration import WealthOSIntegration

class NALALive:
    def __init__(self):
        super().__init__()
        self.wealth_os = WealthOSIntegration()  # NEW
    
    def _on_text_command(self, text: str):
        # Check if it's a wealth command
        if "wealth" in text.lower():
            response = self.wealth_os.handle_command(text)
            return response
        
        # ... rest of your command handling
```

**Voice commands**:
```
"wealth status"                  → Display full status
"wealth run cycle"               → Execute one employee cycle
"wealth show approvals"          → List pending approvals
"wealth approve [approval_id]"   → Approve an action
"wealth reject [approval_id]"    → Reject an action
"wealth kill switch"             → Emergency stop all trading
"wealth reset kill switch"       → Resume trading
```

**HUD integration**:

```python
def update_hud(self):
    wealth_status = self.wealth_os.get_display_status()
    if wealth_status["connected"]:
        self.hud.set_section("wealth", wealth_status["full_status_text"])
        self.hud.set_indicator("trading_risk", wealth_status["kill_switch"])
```

---

### B. DOVE Integration (`wealth_os_dove_integration.py`)

**For**: Market intelligence orchestrator, enriching queries with wealth OS data

**Key features**:
- Automatic query routing (does this question need wealth OS data?)
- Context enrichment for agents
- Multi-agent consensus approval bridge
- Opportunity/signal extraction

**Usage in dove-market-intelligence/backend/ai/orchestrator.py**:

```python
from wealth_os_dove_integration import wealth_os_router

class Orchestrator:
    async def handle(self, text: str, agents_to_call: List[str]):
        # Enrich context with wealth OS data if relevant
        wealth_context = wealth_os_router.query(text)
        
        # Pass to agents with wealth context
        results = {}
        for agent_name in agents_to_call:
            enrichment = wealth_os_router.enrich_agent_context(agent_name)
            result = await self.agents[agent_name].handle(
                text,
                extra_context=enrichment
            )
            results[agent_name] = result
        
        # Synthesize + return
        return await self.synthesize(results, wealth_context)
```

**Automatic routing**:
- "What is my portfolio balance?" → `QueryType.PORTFOLIO_STATUS`
- "Generate trading signals" → `QueryType.TRADING_ANALYSIS`
- "Find new video opportunities" → `QueryType.OPPORTUNITY_SCAN`
- "Check publishing status" → `QueryType.CONTENT_STATUS`
- "Risk exposure check" → `QueryType.RISK_CHECK`

**Agent enrichment**:

```python
# In your agent.handle() method:
wealth_enrichment = wealth_os_router.enrich_agent_context("trading")
# Returns recent trading activity, pending approvals, kill switch state
```

---

### C. Edith Integration (`wealth_os_edith_integration.py`)

**For**: Research/memory orchestrator, long-term trend analysis

**Key features**:
- Automatic periodic sync into Edith's memory system
- Opportunity/signal extraction from logs
- Research topic correlation
- Finance/content/trading metrics tracking

**Usage in edith_prototype/main.py**:

```python
from wealth_os_edith_integration import WealthOSMemory

class EdithApp:
    def __init__(self):
        self.memory = Memory()
        self.wealth_memory = WealthOSMemory(self.memory)
        
        # Start background sync (pulls wealth OS data every minute)
        self.wealth_memory.start_sync_loop(interval_seconds=60)
    
    def analyze_research_topic(self, topic: str):
        # Get wealth OS context for this topic
        correlation = self.wealth_memory.correlate_with_research(topic)
        
        # correlation includes:
        # - wealth_os_context: relevant activity
        # - opportunities: extracted from wealth OS logs
        # - trading_signals: recent trades/signals
        # - recommendations: AI-generated suggestions
        
        return correlation
```

**Memory storage structure**:
```
wealth_os_latest_status          → Current status snapshot
wealth_os_recent_activity        → Last 20 log entries
wealth_os_dept_trading           → Trading agent activity
wealth_os_dept_content           → Content agent activity
wealth_os_dept_opportunity       → Opportunity agent activity
wealth_os_dept_finance           → Finance agent activity
```

---

## Core Client (`unified_wealth_os_client.py`)

All three integrations use the same underlying client. You can also use it directly:

```python
from unified_wealth_os_client import WealthOSClient

client = WealthOSClient(base_url="http://localhost:8000")

# Get status
status = client.get_status()
print(status.ai_model, status.kill_switch_engaged)

# Run a cycle
client.run_cycle()

# Manage approvals
pending = client.get_pending_approvals()
client.approve(pending[0].approval_id, decided_by="human")

# Risk management
if status.kill_switch_engaged:
    print("Trading is halted")
client.reset_kill_switch(authorized_by="human_operator")
```

**Methods**:
- `get_status()` → Full WealthOSStatus
- `get_log_tail(lines=20)` → Recent log entries
- `run_cycle()` → Execute one full cycle
- `run_trading_only()` / `run_content_only()` / `run_opportunity_only()` (convenience methods)
- `get_pending_approvals()` → List of ApprovalRequest
- `approve(approval_id, decided_by)` → Approve action
- `reject(approval_id, decided_by)` → Reject action
- `is_kill_switch_engaged()` → Boolean
- `engage_kill_switch()` → Emergency stop
- `reset_kill_switch(authorized_by)` → Resume trading
- `is_ready()` → Can reach backend
- `health_check()` → Human-readable status

---

## Architecture

```
Your Frontend Systems
  ├── NALA (Mark-XXXIX)
  │   └── wealth_os_nala_integration.py
  │       └── Voice commands, HUD display, approvals
  │
  ├── DOVE (dove-market-intelligence)
  │   └── wealth_os_dove_integration.py
  │       └── Query routing, context enrichment
  │
  └── Edith (edith_prototype)
      └── wealth_os_edith_integration.py
          └── Memory sync, trend analysis
              
           ↓ (All use)
           
    unified_wealth_os_client.py
    └── HTTP client, connection handling, type safety
        
         ↓ (Calls)
         
    Wealth OS Backend (wealth-os-backend/main.py)
    ├── Trading Agent (paper + live with approvals)
    ├── Content Agent (script/storyboard generation)
    ├── Opportunity Agent (research & ranking)
    ├── Finance Agent (tracking & reporting)
    └── Risk Governor (kill switch, 1%/3%/8% limits)
```

---

## Configuration

### Environment Variables (in wealth-os-backend/.env)

```bash
# LLM provider (currently Anthropic)
AI_PROVIDER=anthropic
AI_MODEL=claude-3-5-sonnet-20241022
ANTHROPIC_API_KEY=sk-xxx...

# Trading (Alpaca paper keys)
ALPACA_API_KEY=...
ALPACA_SECRET_KEY=...

# Optional: YouTube publishing
YOUTUBE_CLIENT_SECRET=...
```

### Integration Configuration

Each integration accepts a `base_url` parameter (default: `http://localhost:8000`):

```python
# Connect to production
nala_integration = WealthOSIntegration(base_url="https://wealth-os.mycompany.com")

# Connect to local dev
dove_router = WealthOSRouter(base_url="http://localhost:8000")

# Custom port
edith_wealth = WealthOSMemory(memory, base_url="http://localhost:9000")
```

---

## Approval Workflows

The Wealth OS backend requires human approval for actions that move real money or publish publicly.

### Example: Publishing a Video

```
1. Content Agent generates script → Creates ApprovalRequest
2. NALA HUD shows "Pending approval: Publish video about [topic]"
3. Human user says "wealth approve [approval_id]"
4. Video is published
```

### Example: Rejecting an Action

```
1. Trading Agent suggests live trade → Creates ApprovalRequest
2. DOVE shows "Trade pending approval: BUY 10 AAPL at $180"
3. Orchestrator says "wealth reject [approval_id]"
4. Trade is rejected (paper trade logged instead)
```

---

## Kill Switch (Emergency Stop)

The Risk Governor monitors these limits:
- **1% limit**: Single trade size vs. account
- **3% limit**: Daily drawdown vs. account
- **8% limit**: Monthly loss vs. account

If any limit is exceeded, the kill switch auto-engages.

### Manual Emergency Stop

```python
# Via NALA voice
"wealth kill switch"

# Via DOVE orchestrator
wealth_os_router.client.engage_kill_switch()

# Via Edith research
wealth_memory.client.engage_kill_switch()

# Via direct client
client.engage_kill_switch()
```

All trading stops immediately. Reset only with explicit authorization:

```python
# Via NALA voice
"wealth reset kill switch"

# Via direct client
client.reset_kill_switch(authorized_by="Benjamin")
```

---

## Testing

### Test the Client Directly

```bash
python unified_wealth_os_client.py
# Should show: "Wealth OS backend is online" if backend is running
# Or: "Wealth OS backend is offline" if not running
```

### Test NALA Integration

```bash
python wealth_os_nala_integration.py
# Runs sample voice commands and shows responses
```

### Test DOVE Integration

```bash
python wealth_os_dove_integration.py
# Tests query routing and context enrichment
```

### Test Edith Integration

```bash
python wealth_os_edith_integration.py
# Tests memory sync and correlation
```

---

## Common Issues

### "Connection refused" or "Failed to connect"
- Is Wealth OS backend running? `uvicorn main:app --reload` in `wealth-os-backend/`
- Is it on the right port? Default is `http://localhost:8000`
- Check firewall if connecting over network

### "ANTHROPIC_API_KEY not configured"
- Set `ANTHROPIC_API_KEY` in `wealth-os-backend/.env`
- Restart the backend

### "Alpaca keys missing"
- Set `ALPACA_API_KEY` and `ALPACA_SECRET_KEY` in `.env`
- Get free paper trading keys at alpaca.markets

### Approvals not appearing
- Check kill switch isn't engaged
- Look at backend logs for errors
- Verify the action type is one that requires approval (publishing, live trading)

---

## Next Steps

1. **Start the backend**: `cd wealth-os-backend && uvicorn main:app --reload`
2. **Pick an integration**: Use one or all three
3. **Test basic commands**: "wealth status", "wealth cycle", etc.
4. **Set up automatic approvals**: Add approval UI/workflow to your frontend
5. **Monitor performance**: Use DOVE/Edith to track AI agent effectiveness

---

## Support & Customization

### Extending the Client

Add new methods to `unified_wealth_os_client.py`:

```python
def custom_query(self, params: Dict) -> Dict:
    return self._request("POST", "/custom-endpoint", data=params)
```

### Custom Query Routing in DOVE

Add new QueryType and keywords in `wealth_os_dove_integration.py`:

```python
QueryType.MY_NEW_TYPE = "my_new_type"
self._query_keywords[QueryType.MY_NEW_TYPE] = ["custom", "keywords"]
```

### Custom Memory Aggregation in Edith

Add new analysis methods to `wealth_os_edith_integration.py`:

```python
def get_custom_metric(self) -> Any:
    data = self.edith_memory.retrieve("wealth_os_custom_key")
    return self._analyze_custom_data(data)
```

---

## License & Notes

- **Risk Disclosure**: No system can guarantee profit. Trading involves real risk of loss.
- **Paper Trading**: Default is paper trading only. Live trading requires explicit approvals.
- **Audit Trail**: All approvals logged with timestamp and decision-maker for compliance.
- **Thread Safety**: All integrations are thread-safe and async-compatible.

---

**Ready to connect?** Start with any of the three integrations above. All three can run simultaneously.
