# MOA (My Own AI) — Distributed Local Personal AI OS

**MOA** is a local-first, privacy-preserving personal AI assistant designed to run independently on **Windows 11 PC**, **Android Smartphones**, and **Android Tablets**, while synchronizing encrypted personal data over a **local P2P network**.

## Core Capabilities
- **100% Local AI Execution**: Runs local models (`Qwen3-VL 4B / 2B`, `Qwen 2.5`) via Ollama on Windows and on-device mobile runtimes (`llama.cpp` / ONNX Runtime) on Android.
- **5-Tier Encrypted Memory**: Short-term, Working, Long-term, User Profile, and Procedural memory stored in AES-256-GCM encrypted SQLite with CRUD, search, deduplication, and JSON export.
- **Safe Device Automation & Vision**: Screen capture + OCR/VLM with **Prompt Injection Guard**, protected OS path blocking, **User Approval Gate** (including Double Confirm for critical actions), and **Emergency Stop**.
- **Encrypted P2P LAN Sync**: Direct device-to-device synchronization using AES-256-GCM + HMAC-SHA256, offline queue, and Last-Write-Wins conflict resolution.
- **Unified Dark UI**: 7-screen PySide6 desktop app + adaptive Jetpack Compose Android app (NavigationBar for phones, NavigationRail for tablets).

## Recommended Hardware Profiles
- **Windows PC (RTX 4060 Ti 8GB VRAM / 32GB RAM)**: `qwen3-vl:4b` (Q4_K_M, `num_ctx=4096`)
- **Android Flagship (Galaxy S26+ / Tab S11 Ultra, 12GB+ RAM)**: `qwen3-vl-2b-q4_k_m`

## Quick Start (Windows)
```powershell
pip install -r desktop/windows/requirements.txt
ollama pull qwen3-vl:4b
python desktop/windows/main.py
```

## Build Standalone Installers via GitHub Actions
1. Push this repository to GitHub (`main` branch).
2. Open the **Actions** tab:
   - `Build MOA Windows Desktop (.exe)` → downloads `MOA-Windows-x64.exe` & `MOA-Windows-x64-Portable.zip`.
   - `Build MOA Android App (.apk)` → downloads `app-debug.apk` & `app-release.apk`.
3. Tag a release (`git tag v1.0.0 && git push origin v1.0.0`) to automatically create a GitHub Release with both binaries attached.
