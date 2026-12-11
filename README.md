# CivilVision · 드론 사진 기반 교량 균열 AI 점검

AI:ON 2026 출품작 (팀 시빌비전 · CivilVision)

드론으로 찍은 교량 사진 폴더 하나를 넣으면, AI가 균열을 찾고 3D 모델 위 실제 위치에 올린 뒤
외관조사망도·QGIS 지도·Excel 균열 목록·결과 보고서까지 자동으로 만듭니다.
균열인지, 얼마나 위험한지의 최종 판단은 전문가가 합니다.

**프로그램 소개서 (PDF, 14쪽):** [docs/CivilVision_Program_Introduction.pdf](docs/CivilVision_Program_Introduction.pdf)

## 흐름

```
드론 사진 폴더
  → 균열 탐지 (YOLO 분할)            crack_pipeline.py
  → 3D 재구성 · 조각 맞추기 (SfM)     sfm_only.py, piece_align.py
  → QR 측량 표지로 국가 좌표 맞춤     qr_gcp.py, tag_georef.py, korea_tm.py
  → 균열을 3D 위에 하나로 합침        project_to_3d.py
  → 길이·폭 계산 (파이썬)             crack_width.py, cracks_io.py
  → 곧은 이음선 분리                  joint_lines.py
  → 주요 균열 고르기                  critical.py
  → 외관조사망도 · QGIS · Excel · 보고서
                                      make_elevation.py, make_qgis_*.py, make_report.py
  → 깊이는 사진으로 못 재므로 초음파 측정표로   crack_depth.py
```

전체 실행: `bridgecrack.py` (사진 폴더 → 결과물 한 번에)

## 폴더

| 폴더·파일 | 내용 |
|---|---|
| `bridgecrack.py` | 전체 실행 |
| `app/` | 관리 화면 (`server.py` + 화면 HTML) - 3D 분석 화면, 결과물 내려받기 |
| `viewer/` | 3D 뷰어 |
| `qgis_tools/` | QGIS 안에서 쓰는 균열 AI 도구 |
| `pen/` | 부재별 상태평가 등급 초안 기준표 (결정은 책임기술자) |
| `retrain/` | 탐지 모델 학습 도구 |
| `tools/` | 실행 보조 스크립트 |
| `tests/` | 시험 코드 |

## 실행

```
설치.bat                 # 파이썬 패키지 설치 (requirements.txt)
균열분석_관리화면.bat     # 관리 화면 열기 (http://localhost:8770)
균열분석_실행.bat         # 사진 폴더 분석
```

## 이 저장소에 없는 것

드론 사진, 3D 모델, 학습된 모델 가중치, 분석 결과, 판정 기록은 용량과 자료 권리 때문에 넣지 않았습니다.
그래서 이 코드만으로는 바로 돌아가지 않고, 같은 형식의 사진·모델을 준비해야 합니다.
스크립트 안의 `C:\CivilVision\...` 경로는 예시이니 각자 환경에 맞게 바꿔 쓰세요.

## 만든 방법

프로그램은 Claude Code(Anthropic)로 함께 짰습니다.
