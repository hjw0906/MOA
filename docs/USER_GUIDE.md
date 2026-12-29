# MOA 사용 및 배포 가이드

## 1. GitHub에 올려 자동 빌드받기 (가장 간편한 방법)
1. 압축 해제한 `MOA` 폴더를 새 GitHub 저장소에 Push 합니다.
2. GitHub 저장소의 **Actions** 탭에서 자동으로 실행되는 워크플로우가 끝나면 Artifacts에서 다운로드합니다.
   - Windows: `MOA-Windows-x64.exe`
   - Android: `app-release.apk` (또는 `app-debug.apk`)

## 2. 로컬 PC에서 직접 실행 / 빌드
```powershell
cd MOA
.\scripts\build_windows.ps1
```
생성 위치: `dist\MOA-Windows-x64.exe`

## 3. Windows PC ↔ Android P2P 동기화 연결
1. 두 기기를 같은 Wi-Fi / LAN에 연결합니다.
2. 양쪽 기기의 **[기기 · 동기화]** 메뉴에서 동일한 **P2P 공유 암호키**를 입력합니다.
3. Android 앱에 Windows PC의 로컬 IP와 포트(`http://<PC_IP>:8765`)를 추가한 뒤 **동기화**를 누릅니다.
