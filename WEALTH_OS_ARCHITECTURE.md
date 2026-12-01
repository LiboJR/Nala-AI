# Unified Wealth OS Integration — Architecture

## System Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                          YOUR AI FRONTENDS                              │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                           │
│  ┌──────────────────┐    ┌──────────────────┐    ┌──────────────────┐  │
│  │ NALA             │    │ DOVE             │    │ Edith            │  │
│  │ (Mark-XXXIX)     │    │ (Market Intel)   │    │ (Research)       │  │
│  │                  │    │                  │    │                  │  │
│  │ • Voice control  │    │ • Query routing  │    │ • Memory sync    │  │
│  │ • HUD display    │    │ • Enrichment     │    │ • Trend analysis │  │
│  │ • Approvals UI   │    │ • Multi-agent    │    │ • Correlation    │  │
│  └────────┬─────────┘    └────────┬─────────┘    └────────┬─────────┘  │
│           │                       │                       │             │
│           └───────────────┬───────┴───────────────┬───────┘             │
│                           │                       │                     │
└───────────────────────────┼───────────────────────┼─────────────────────┘
                            │                       │
                 ┌──────────▼───────────────────────▼──────────┐
                 │   UNIFIED INTEGRATION LAYER                 │
                 ├──────────────────────────────────────────────┤
                 │                                              │
                 │  wealth_os_nala_integration.py             │
                 │  ├─ handle_command(text)                  │
                 │  ├─ get_display_status()                 │
                 │  └─ start_background_cycle()             │
                 │                                            │
                 │  wealth_os_dove_integration.py            │
                 │  ├─ classify_query(text)                 │
                 │  ├─ should_route_to_wealth_os()          │
                 │  ├─ enrich_agent_context(dept)           │
                 │  └─ approve_from_orchestrator()          │
                 │                                            │
                 │  wealth_os_edith_integration.py           │
                 │  ├─ sync_status()                        │
                 │  ├─ get_wealth_context(topic)            │
                 │  ├─ correlate_with_research()            │
                 │  └─ start_sync_loop()                    │
                 │                                            │
                 └──────────────┬───────────────────────────┘
                                │
                    ┌───────────▼──────────┐
                    │                      │
                    │ unified_wealth_os_   │
                    │ client.py            │
                    │                      │
                    │ • HTTP requests      │
                    │ • Error handling     │
                    │ • Type safety        │
                    │ • Connection pooling │
                    │ • Graceful offline   │
                    │                      │
                    └───────────┬──────────┘
                                │
                                │ HTTP
                                │
                ┌───────────────▼─────────────────┐
                │                                 │
                │   WEALTH OS BACKEND             │
                │   (wealth-os-backend/)          │
                │                                 │
                ├─────────────────────────────────┤
                │                                 │
                │  EmployeeOrchestrator           │
                │  ├─ orchestrator.py             │
                │  ├─ agents/                     │
                │  │  ├─ trading_agent.py        │
                │  │  ├─ content_agent.py        │
                │  │  ├─ opportunity_agent.py    │
                │  │  └─ finance_agent.py        │
                │  └─ core/                       │
                │     ├─ risk_governor.py        │
                │     └─ approvals.py            │
                │                                 │
                └─────────────────────────────────┘
```

---

## Data Flow: Voice Command Example

```
User: "wealth status"
     │
     ▼
NALA._on_text_command(text)
     │
     ├─ Detects "wealth" prefix
     │
     ▼
WealthOSIntegration.handle_command("wealth status")
     │
     ├─ Routes to _cmd_status()
     │
     ▼
WealthOSClient.get_status()
     │
     ├─ GET /status
     ├─ GET /ai-status
     │
     ▼
wealth_os_backend/main.py responds with status data
     │
     ├─ ai_provider: "anthropic"
     ├─ ai_model: "claude-3-5-sonnet"
     ├─ ai_enabled: true
     ├─ kill_switch_engaged: false
     ├─ pending_approvals: []
     ├─ log_tail: [...]
     │
     ▼
WealthOSClient returns WealthOSStatus object
     │
     ├─ client.health_check() formats for display
     │
     ▼
Integration returns voice-friendly string
     │
     ├─ "Wealth OS Status:\n AI: ✓ (anthropic/claude-3-5-sonnet)\n..."
     │
     ▼
NALA speaks the response to user
```

---

## Data Flow: Query Routing (DOVE Example)

```
User: "Should I trade AAPL?"
     │
     ▼
DOVE orchestrator.handle(text, agents_to_call=[...])
     │
     ├─ Calls wealth_os_router.query(text)
     │
     ▼
WealthOSRouter.classify_query("Should I trade AAPL?")
     │
     ├─ Detects "trade" keyword
     │
     ▼
Returns: QueryType.TRADING_ANALYSIS
     │
     ├─ should_route_to_wealth_os() → True
     │
     ▼
WealthOSRouter._trading_query()
     │
     ├─ WealthOSClient.get_status()
     │
     ├─ Filters log: dept == "trading"
     │
     ├─ Extracts recent_trades, pending_approvals
     │
     ▼
Returns enrichment dict:
     ├─ type: "trading_analysis"
     ├─ kill_switch_engaged: false
     ├─ recent_trades: [...]
     ├─ pending_approvals: [...]
     │
     ▼
DOVE agent.handle(text, extra_context=enrichment)
     │
     ├─ Agent uses wealth OS context in decision
     │
     ▼
Orchestrator synthesizes response with wealth OS data
     │
     ├─ "AAPL looks strong. Recent wealth OS trading shows..."
```

---

## Data Flow: Memory Sync (Edith Example)

```
EdithApp.__init__()
     │
     ├─ self.wealth_memory = WealthOSMemory(self.memory)
     │
     ├─ self.wealth_memory.start_sync_loop(interval_seconds=60)
     │
     ▼
[Background Thread Every 60 seconds]
     │
     ├─ WealthOSMemory.sync_status()
     │
     ▼
WealthOSClient.get_status()
     │
     ├─ GET /status → Full status with all logs
     │
     ▼
Parse and store in Edith memory:
     ├─ wealth_os_latest_status
     │  ├─ timestamp
     │  ├─ ai_enabled
     │  ├─ kill_switch_engaged
     │  └─ pending_approvals
     │
     ├─ wealth_os_recent_activity (last 20 entries)
     │
     ├─ wealth_os_dept_trading
     │  ├─ count: 5
     │  └─ recent: ["AAPL: buy signal", ...]
     │
     ├─ wealth_os_dept_content
     │  ├─ count: 2
     │  └─ recent: ["Script drafted: ...", ...]
     │
     ├─ wealth_os_dept_opportunity
     │  ├─ count: 1
     │  └─ recent: ["Found 3 opportunities: ..."]
     │
     └─ wealth_os_dept_finance
        ├─ count: 1
        └─ recent: ["30d report: revenue $X..."]
     │
     ▼
[When Edith analyzes a research topic]
     │
     ├─ wealth_memory.correlate_with_research("tech stocks")
     │
     ▼
Returns correlation with:
     ├─ wealth_os_context (relevant entries)
     ├─ opportunities (from wealth OS logs)
     ├─ trading_signals (recent trades)
     └─ recommendations (AI analysis)
```

---

## Component Interaction Matrix

| Source | Target | Message Type | Use Case |
|--------|--------|--------------|----------|
| NALA | Wealth OS | REST/HTTP | Voice control, approvals, status |
| DOVE | Wealth OS | REST/HTTP | Context enrichment, routing |
| Edith | Wealth OS | REST/HTTP | Periodic sync (60s) |
| Wealth OS | NALA | Status updates | HUD refresh, voice responses |
| Wealth OS | DOVE | Context data | Agent enrichment, synthesis |
| Wealth OS | Edith | Activity logs | Memory storage, trends |

---

## Thread Safety Model

```
┌─────────────────────────────────────────┐
│         Shared State / Lock              │
├─────────────────────────────────────────┤
│                                         │
│  NALALive._perf_lock (RLock)            │
│  WealthOSIntegration._lock (RLock)      │
│  WealthOSMemory._lock (RLock)           │
│  WealthOSClient._session (requests)     │
│                                         │
└─────────────────────────────────────────┘
           ▲            ▲            ▲
           │            │            │
      ┌────┘            │            └────┐
      │                 │                 │
   Main Thread    Playback Worker    Async Event
     (NALA UI)      (Speech)           Loop
      (Tkinter)      (Thread)          (Edith)
```

All integrations use `threading.RLock()` to prevent race conditions:
- **Non-blocking**: Never hold locks during I/O
- **Reentrant**: Can acquire same lock multiple times
- **Consistent**: Always acquire in same order

---

## Approval Workflow

```
Wealth OS Agent Triggers Action
     │
     ├─ Requires approval? (live trading, publishing, high-risk)
     │
     ▼
EmployeeOrchestrator creates ApprovalRequest
     │
     ├─ approval_id: UUID
     ├─ dept: "trading" | "content" | etc.
     ├─ action: Description
     ├─ status: "pending"
     │
     ▼
Frontend gets pending approvals
     │
     ├─ NALA HUD: Shows approval buttons
     ├─ DOVE Orchestrator: Routes to human reviewer
     ├─ Edith Memory: Stores in approval log
     │
     ▼
Human decision
     │
     ├─ Approve: wealth_os_client.approve(approval_id, decided_by="me")
     └─ Reject: wealth_os_client.reject(approval_id, decided_by="me")
     │
     ▼
Backend executes or logs decision
     │
     └─ Action → Log entry with timestamp + decision-maker
```

---

## Kill Switch Architecture

```
                    Risk Governor (Backend)
                         │
        ┌────────────────┼────────────────┐
        │                │                │
        ▼                ▼                ▼
    1% Check        3% Check        8% Check
   (Per-trade)     (Daily)         (Monthly)
        │                │                │
        └────────────────┼────────────────┘
                         │
                ┌────────▼────────┐
                │ Limit Exceeded? │
                └────────┬────────┘
                         │
                    ┌────▼────┐
                    │   YES   │
                    └────┬────┘
                         │
                    ┌────▼─────────────────┐
                    │ ENGAGE KILL SWITCH   │
                    │ STOP ALL TRADING     │
                    └────┬─────────────────┘
                         │
        ┌────────────────┼────────────────┐
        │                │                │
        ▼                ▼                ▼
     NALA          DOVE Agents        Edith
   "Kill Switch  "Cannot execute     "Trading
    Engaged"      trade: K.S."        Halted"
        │                │                │
        └────────────────┼────────────────┘
                         │
           Manual Reset (Authorized Only)
           ├─ "wealth reset kill switch"
           ├─ DOVE orchestrator decision
           └─ Direct API call
                         │
                    ┌────▼────┐
                    │ RESUME   │
                    │ TRADING  │
                    └──────────┘
```

---

## Error Handling Strategy

```
API Call
     │
     ├─ Success (200-299)
     │  └─ Return parsed JSON
     │
     └─ Error (network, timeout, API error)
        │
        ├─ Log error with context
        │
        ├─ Raise WealthOSConnectionError
        │
        ├─ Integration catches
        │
        └─ Return graceful fallback
           ├─ NALA: "Wealth OS offline"
           ├─ DOVE: None (skip enrichment)
           └─ Edith: Last known state (no crash)
```

---

This architecture ensures:
- ✅ **Scalability**: Loosely coupled, easily add more frontends
- ✅ **Reliability**: Graceful degradation, no cascading failures
- ✅ **Safety**: Kill switch, approvals, audit trail
- ✅ **Maintainability**: Clear separation of concerns
- ✅ **Testability**: Each layer independently testable
