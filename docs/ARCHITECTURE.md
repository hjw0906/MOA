# MOA Architecture Overview

```
MOA/
├── core/
│   ├── agent/          # MOAAgent unified orchestrator
│   ├── executor/       # Multi-step ExecutionEngine (approval, retry, verification, cancel)
│   ├── hardware/       # CPU/RAM/GPU/VRAM detector & automatic model recommender
│   ├── memory/         # 5-tier AES-256-GCM encrypted SQLite MemoryStore
│   ├── model_manager/  # Swappable backend interface + Ollama REST client + benchmark
│   ├── planner/        # Natural-language TaskPlanner (LLM + deterministic offline fallback)
│   ├── security/       # PermissionPolicy, Protected Path Guard, ApprovalManager, AuditLogger, Crypto
│   └── voice/          # Modular offline-first TTS/STT engine
├── shared/
│   ├── prompts/        # System persona, task planner, and screen analysis prompts
│   ├── protocols/      # Encrypted P2P sync envelope & LWW merge logic
│   ├── schemas/        # Shared dataclasses (TaskPlan, MemoryEntry, HardwareProfile, etc.)
│   └── tools/          # Unified ToolDefinition & ToolRegistry
├── sync/               # ThreadingHTTPServer P2P node + AES-GCM/HMAC transport + offline queue
├── desktop/windows/    # PySide6 7-screen Desktop App + Win32 Vision & Automation + PyInstaller spec
├── mobile/android/     # Kotlin + Jetpack Compose Adaptive App + Accessibility Service + SyncClient
├── scripts/            # Local Windows PowerShell & Android Gradle build scripts
├── .github/workflows/  # CI/CD pipelines for Windows .exe, Android .apk, and GitHub Releases
└── tests/              # Comprehensive unit & end-to-end test suite
```
