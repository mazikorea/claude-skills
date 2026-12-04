---
name: llm-model-selector
description: Use when the user asks to compare or score LLM models or reasoning/effort levels (Claude Opus/Sonnet/Haiku, ChatGPT/GPT, Gemini, Grok) by capability, cost or speed, asks for the latest model score table or graph, or asks which model and effort fits a task. 트리거 "모델 점수", "최신 버전 점수 보여줘", "소넷 오퍼스 비교", "제미나이 점수", "추론 등급", "어떤 모델 써야 해", "모델 추천".
---

# LLM 모델·추론 등급 선택

점수는 항상 **이번에 새로 받은 원천**으로 낸다. 모델 이름·가격·점수를 기억이나 블로그 요약으로 채우지 않는다(2026-12-04: 2차 블로그의 단계별 비용이 원본과 2배 가까이 달랐음).

## 실행

```bash
python3 -I ~/.claude/skills/llm-model-selector/scripts/llm_scores.py
```

| 요청 | 옵션 |
|---|---|
| 모델 이름을 몇 개 불러도 ("소넷·오퍼스·제미나이 점수") | **필터 없이** 실행. Claude·ChatGPT·Gemini·Grok 4계열을 모두 보고하고 부른 모델을 먼저 놓는다 |
| "○○만"이라고 한정했을 때만 | `--models sonnet,opus` (계열명 claude/chatgpt/gemini/grok 가능) |
| 비용 중시·속도 중시 | `--weights 30,50,20` (능력,비용,속도 순, 기본 50,25,25) |

결과: `~/Downloads/llm-scores/llm-scores-날짜.{html,md,json}` (`--models`를 쓰면 날짜 뒤에 `-filtered`)

`--models`는 점수표·그래프만 좁힌다. 업무별 추천은 항상 전체 모델 기준이다. "최신"은 원천에서 폐기(deprecated) 표시가 없는 모델 전부이며, 원천에 출시일이 없으므로 임의로 대표 모델을 골라 빼지 않는다.

## 보고

1. HTML(그래프+전체 표)을 `SendUserFile`(`display: render`)로 보낸다.
2. 채팅은 **한 칸에 값 하나**. 결과 md에서 그대로 옮기며 순서는:
   - 결론 1~2줄
   - **지능순 표**(기본 형식): 순위 | 모델·추론등급 | 지능지수 | 비용 | 속도 | 종합. 항목 = 모델·추론등급 1개, 지능지수 높은 순, 항목을 빼거나 대표 모델로 줄이지 않는다
   - **난이도별 가성비 표**: 난이도마다 한 줄. 열 = 난이도 | 내 업무 | 기준 | 전체 가성비 | Claude 가성비. 다른 계열은 요청하면 보인다
   - 추론 단계는 한글(낮음·중간·높음·매우높음·최대)
3. 아래 읽는 법을 각각 한 줄로 덧붙인다.

## 점수 정의

| 점수 | 계산 |
|---|---|
| 능력 | 지능지수 ÷ 전체 모델 최고 지능지수 × 100 |
| 비용 | 작업당 USD, $0.02=100 ~ $15=0 로그 |
| 속도 | 작업당 소요시간, 1분=100 ~ 45분=0 로그 |
| 종합 | 가중 평균 (기본 50/25/25) |

## 읽는 법

- **종합 점수만으로 고르지 않는다.** 싸고 빠른 약한 모델이 높게 나온다. 가성비는 "난이도 기준(지능지수·시간) 통과 → 그중 비용·속도 점수 합 1위"다. 종합은 능력이 절반이라 쉬운 업무에도 센 모델을 올리므로 참고값이다.
- 원천은 평가기관 1곳(신뢰도 ★★). 지수는 한국어 문안 품질·도구 사용 습관을 직접 재지 않는다.
- 비용은 API 정가 기준이다. 구독 요금제(Claude·ChatGPT·Gemini 앱)의 한도 차감과 다르다.
- 표에 있다고 지금 환경에서 호출 가능한 것은 아니다. 적용 전에 실제 호출 경로를 확인한다.

## 내 업무 적용

난이도 구분·내 업무 목록·기준은 비공개 `~/.claude/references/llm-model-work-profile.json`. 업무가 늘거나 "이 업무엔 약하다/과하다"는 피드백이 오면 이 파일만 고친다.

점수표를 보여주는 것은 조회다. 실제 배정(`mazi-efficiency` 표, `settings.json`의 서브에이전트 모델, Buddy 설정)은 사용자가 적용하라고 할 때만 바꾼다.

## 실패

`PARSE_FAILED`·네트워크 오류면 원천 구조가 바뀐 것이다. 파서를 고치고 다시 실행한다. 못 고치면 `~/Downloads/llm-scores/`의 마지막 결과를 **날짜를 밝혀** 보여주고 최신이 아니라고 말한다.
