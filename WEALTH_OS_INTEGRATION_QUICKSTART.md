# Unified Wealth OS Integration — Quick Start

**30 seconds to connect any frontend to AI Wealth OS**

---

## Step 1: Start the Backend

```bash
cd wealth-os-backend
pip install -r requirements.txt
cp .env.example .env
# Fill in ANTHROPIC_API_KEY and ALPACA keys in .env
uvicorn main:app --reload
```

Backend will be at `http://localhost:8000`

---

## Step 2: Choose Your Integration

### If using NALA (Mark-XXXIX)

Add to `Mark-XXXIX-main/main.py`:

```python
from wealth_os_nala_integration import WealthOSIntegration

class NALALive:
    def __init__(self):
        super().__init__()
        self.wealth_os = WealthOSIntegration()  # NEW LINE
    
    def _on_text_command(self, text):
        # Check wealth commands first
        if text.lower().startswith("wealth"):
            return self.wealth_os.handle_command(text)
        # ... rest of command handling
```

**Test voice commands:**
- "wealth status"
- "wealth run cycle"
- "wealth show approvals"

---

### If using DOVE (dove-market-intelligence)

Add to `backend/ai/orchestrator.py`:

```python
from wealth_os_dove_integration import wealth_os_router

class Orchestrator:
    async def handle(self, text, agents_to_call):
        # Enrich with wealth OS context if relevant
        wealth_context = wealth_os_router.query(text)
        
        # Pass to agents + synthesize with wealth data
        results = await self._run_agents(agents_to_call, wealth_context)
        return await self.synthesize(results, wealth_context)
```

---

### If using Edith (edith_prototype)

Add to `main.py`:

```python
from wealth_os_edith_integration import WealthOSMemory

class EdithApp:
    def __init__(self):
        self.memory = Memory()
        self.wealth_memory = WealthOSMemory(self.memory)
        self.wealth_memory.start_sync_loop(interval_seconds=60)  # Auto-sync
```

---

## Step 3: Test

```bash
# Make sure backend is running, then:
python unified_wealth_os_client.py
# Should show: ✓ Wealth OS backend is online
```

---

## Voice Commands (NALA)

```
"wealth status"                    → Full status
"wealth cycle"                     → Run all agents
"wealth show approvals"            → Pending actions
"wealth approve [id]"              → Approve action
"wealth reject [id]"               → Reject action
"wealth kill switch"               → Emergency stop
"wealth reset kill switch"         → Resume trading
```

---

## API Calls (Any System)

```python
from unified_wealth_os_client import WealthOSClient

client = WealthOSClient()

# Check status
if not client.is_ready():
    print("Backend offline")

# Run a cycle
client.run_cycle()

# Manage approvals
pending = client.get_pending_approvals()
client.approve(pending[0].approval_id, decided_by="me")

# Risk management
if client.is_kill_switch_engaged():
    client.reset_kill_switch(authorized_by="me")
```

---

## What Each Integration Does

| System | Use Case | Key Methods |
|--------|----------|-------------|
| **NALA** | Voice commands, HUD display | `handle_command()`, `get_display_status()` |
| **DOVE** | Query routing, enrichment | `should_route_to_wealth_os()`, `enrich_agent_context()` |
| **Edith** | Memory sync, research | `sync_status()`, `correlate_with_research()` |

---

## Full Documentation

See [`WEALTH_OS_INTEGRATION.md`](WEALTH_OS_INTEGRATION.md) for:
- Detailed API reference
- Architecture diagram
- Approval workflows
- Kill switch management
- Troubleshooting
- Custom extensions

---

## Files Created

```
e:\NALA 2.1\
├── unified_wealth_os_client.py          ← Core client (use this)
├── wealth_os_nala_integration.py        ← For NALA/Mark-XXXIX
├── wealth_os_dove_integration.py        ← For DOVE market intel
├── wealth_os_edith_integration.py       ← For Edith research
├── WEALTH_OS_INTEGRATION.md             ← Full docs
└── WEALTH_OS_INTEGRATION_QUICKSTART.md  ← This file
```

All ready to import and use!

---

**Next:** Start the backend, add one import to your chosen frontend, test with a voice command or API call. Done!
