---
name: cafe24-commerce-design
description: Build, redesign, test, and safely release Cafe24 storefronts through a Figma-first workflow. Use for Cafe24 homepage or skin redesigns, pixel-level UI edits, responsive mobile/desktop work, menu or link fixes, product-list and product-detail improvements, preview/demo requests, skin backup and cloning, pre-release QA, approval-gated deployment, live verification, rollback, and reusable commerce design systems for COSSET COSSET or MAZI UNTITLED.
---

# Cafe24 Commerce Design

Create the editable Figma design first, implement only in a cloned Cafe24 skin, and move to the representative skin only after explicit approval and verification.

## Required workflow

1. Read `references/safety-release-workflow.md` before any Cafe24 write.
2. Read `references/design-system-scope.md` when creating or changing Figma foundations, components, or screens.
3. Establish a project `CURRENT-STATE.md` and `state-ledger.json`. Record objective, exclusions, exact IDs, last known-good state, validations, and next action.
4. Audit the public storefront read-only at mobile and desktop sizes. Separate functional defects from design preferences.
5. Inventory the current Figma file, Cafe24 skin, assets, fonts, categories, modules, and existing work before creating anything. Do not duplicate.
6. Build in this order: tokens and styles, reusable components, mobile screens, desktop screens, interaction states, clickable prototype.
7. Validate every phase with structural readback and rendered screenshots. Fix failures before building on them.
8. Back up HTML/CSS/JS and image assets separately. Clone PC and mobile skins. Implement only in the clone.
9. Test the clone against `references/qa-matrix.md`, and hand the clone to an independent read-only session using the `cafe24-skin-qa` skill (PASS/WARN/FAIL; never self-certify). Preserve order, payment, login, and Cafe24 modules unless the approved scope explicitly changes them.
10. Show the preview and receive explicit approval before representative-skin switching or any live write.
11. After release, re-read the live site, run smoke tests, and retain the previous skin as rollback.
12. 배포 후 오류 0건 게이트 (2026-12-12 준선님 지시, 모든 라이브 쓰기 공통 — 작은 1줄 수정 포함):
    - 라이브 반영이 끝나면 독립 세션이 `cafe24-skin-qa`의 `run_all.mjs --mode full`로 **직전 기준선** 대비 검수한다.
    - 신규 이슈는 오늘 변경 기인 / 다른 요인 / 오탐으로 분류한다.
    - **변경 기인 오류 0건**일 때만 완료다. 1건이라도 있으면 즉시 롤백한다.
    - 통과하면 기존 기준선을 `baselines/<brand>.bak-<날짜>`로 백업한 뒤 `--mode baseline`으로 재저장한다. 그래야 다음 배포가 '직전'과 비교된다.
13. Cafe24 서버는 스킨 소스 안의 `<head>` 리터럴마다(주석·JS 문자열 안 포함) 자기 head 블록(jet.js)을 끼워 넣는다.
    - 삽입하는 JS·주석에 `<head>` `<body>` `<script>` `</script>` `<html>` 글자를 쓰지 않는다.
    - 저장 전 게이트: 삽입 블록 안에 `<` 뒤 영문자·`/`·`!`·`?`가 0건, `{$`가 0건이어야 한다.
    - 위 게이트는 눈으로 보지 말고 `scripts/check_insert_tags.py`로 돌린다. 스킨 파일을 저장하는 모든 경로(편집기·FTP·스크립트)에서 PASS 영수증이 없으면 저장하지 않는다. 명령과 순서는 `references/safety-release-workflow.md`의 "Insert-tag gate"를 따른다.
    - 검증은 받은 HTML에 주입한 시험이 아니라, 카페24 서버를 거친 실제 라이브 응답(PC·모바일 UA 다회)으로 한다. (사고 R3.1-010)

## Non-negotiable boundaries

- Never edit the representative production skin during design or preview work.
- Never switch representative skin, deploy, delete, pay, publish, or change permissions without preview and explicit user approval.
- The user handles passwords, OTP, CAPTCHA, and genuinely missing permissions.
- A successful command is not completion. Require target readback plus visual or functional verification.
- Do not treat Cafe24 HTML backup as an image backup; preserve image files separately.
- Do not replace Cafe24 checkout, authentication, order, or payment logic with mock behavior.

## Recovery loop

On failure, capture the exact action, target, error, and last known-good state. Diagnose first, apply the smallest correction, retry once with changed conditions, and read the target back. Continue until success or a real user boundary. Never repeat an unchanged failing action. If unresolved, leave a situation report with attempts, evidence, preserved artifacts, and next options.

## Figma execution

Load the applicable official Figma skills before their tools. Use `figma-use` for writes, `figma-generate-library` for variables/components, and `figma-generate-design` for composed screens. Use deterministic names and return every created or mutated node ID. Keep all Figma writes sequential.

## Completion report

Report the Figma link, preview location, changed scope, checks run, PASS/WARN/FAIL result, production status, rollback target, and unresolved items. State clearly whether the live site changed.
