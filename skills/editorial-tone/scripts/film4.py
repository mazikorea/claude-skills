"""film4: 사진 묶음 전체 톤을 맞추는 필터 모델(Lab 공간, 색·밝기 곡선만 변경, 픽셀 생성 없음).
구성: ① 밝기 곡선(구간 기울기 8개+검정 띄우기) ② 색상대 6개의 색상 이동·채도 ③ 밝기별 채도(그림자·하이라이트)
      ④ 그림자·중간·하이라이트 색 틴트(a,b) ⑤ 전체 채도.
입력은 film2.normalize()를 거친 sRGB(float 0~1)."""
import numpy as np
from tone import rgb2lab, lab2rgb

KN = np.array([0, 8, 20, 35, 50, 65, 80, 92, 100], np.float32)   # 입력 L 매듭
HC = np.array([40, 100, 150, 210, 270, 330], np.float32)         # 색상대 중심(도): 주황·황·초록·청록·파랑·마젠타
KEYS = (['y0'] + [f's{i}' for i in range(8)] + ['sat', 'cs_sh', 'cs_hi']
        + [f'hs{i}' for i in range(6)] + [f'cb{i}' for i in range(6)]
        + ['sh_a', 'sh_b', 'md_a', 'md_b', 'hi_a', 'hi_b'] + ['wb_a', 'wb_b'])
BOUNDS = dict(y0=(0, 22), sat=(0.7, 1.25), cs_sh=(0.7, 1.25), cs_hi=(0.7, 1.25),
              sh_a=(-8, 8), sh_b=(-10, 10), md_a=(-6, 6), md_b=(-8, 10), hi_a=(-6, 6), hi_b=(-8, 10), wb_a=(-6, 6), wb_b=(-12, 12))
for i in range(8): BOUNDS[f's{i}'] = (0.6, 1.5) if i in (0, 1, 6, 7) else (0.5, 1.7)   # 양끝 구간은 기울기 ≥0.6: 검정 뭉개짐·하이라이트 날림 방지
for i in range(6): BOUNDS[f'hs{i}'] = (-14, 14) if i else (-6, 6); BOUNDS[f'cb{i}'] = (0.6, 1.35) if i else (0.85, 1.2)   # 0번=주황(피부 대역)은 좁게
IDENT = dict(y0=0, sat=1, cs_sh=1, cs_hi=1, sh_a=0, sh_b=0, md_a=0, md_b=0, hi_a=0, hi_b=0, wb_a=0, wb_b=0,
             **{f's{i}': 1.0 for i in range(8)}, **{f'hs{i}': 0.0 for i in range(6)}, **{f'cb{i}': 1.0 for i in range(6)})


def curve(p):
    """매듭별 출력 L: y0 + 구간 기울기 누적(기울기 ≥0.3이라 항상 단조 증가)."""
    dx = np.diff(KN); y = np.concatenate([[p['y0']], p['y0'] + np.cumsum([p[f's{i}'] * dx[i] for i in range(8)])])
    return np.clip(y, 0, 100).astype(np.float32)


def grade_lab(lab, p):
    L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    ww = np.clip(L / 35, 0, 1)                                              # 색온도·색조 보정(그림자 끝은 제외)
    a = a + p.get('wb_a', 0.0) * ww; b = b + p.get('wb_b', 0.0) * ww
    L2 = np.interp(L, KN, curve(p)).astype(np.float32)
    C = np.hypot(a, b); h = np.degrees(np.arctan2(b, a)) % 360
    d = np.abs((h[..., None] - HC + 180) % 360 - 180)                      # 색상대까지 거리
    w = np.clip(1 - d / 60, 0, 1)                                           # 60° 간격 삼각 가중(합=1)
    dh = (w * np.array([p[f'hs{i}'] for i in range(6)], np.float32)).sum(-1) * np.clip(C / 8, 0, 1)
    cb = np.exp((w * np.log(np.array([p[f'cb{i}'] for i in range(6)], np.float32))).sum(-1))
    csL = np.interp(L2, [0, 50, 100], [p['cs_sh'], 1.0, p['cs_hi']])
    C2 = C * p['sat'] * cb * csL; h2 = np.radians(h + dh)
    a2, b2 = C2 * np.cos(h2), C2 * np.sin(h2)
    sh = np.clip(1 - (L2 - 10) / 40, 0, 1); hi = np.clip((L2 - 55) / 35, 0, 1); md = np.clip(1 - sh - hi, 0, 1)
    a2 = a2 + p['sh_a'] * sh + p['md_a'] * md + p['hi_a'] * hi
    b2 = b2 + p['sh_b'] * sh + p['md_b'] * md + p['hi_b'] * hi
    return np.stack([L2, a2, b2], -1)


def apply(rgb, p, strength=1.0):
    """strength 0~1(기본 1): 0이면 원본, 1이면 필터 전체. 파라미터를 항등값 쪽으로 섞어 과보정·뭉개짐을 줄인다."""
    if strength < 1.0: p = {k: IDENT[k] + strength * (p.get(k, IDENT[k]) - IDENT[k]) for k in IDENT}
    return lab2rgb(grade_lab(rgb2lab(rgb), p))
