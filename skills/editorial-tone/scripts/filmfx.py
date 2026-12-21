"""필름 질감 효과(filmfx): 어떤 필터 결과 위에 얹는 마무리 단계. 픽셀 생성 없음.
  halation(밝은 곳 둘레 붉은 번짐) + 매트 검정 + 하이라이트 눌림 + 작은 입자(휘도 위주).
  디테일을 깎는 흐림(soft)은 기본 0 — 2026-12-21 육안: 흐림+굵은 입자는 '저화질'로 보임."""
import numpy as np
from film3 import gaussian_filter as blur

DEFAULT = dict(
    black=0.015,   # 검정 바닥 들림(0~1)
    white=0.980,   # 흰색 상한
    hal=0.55,      # 빛 번짐 세기
    soft=0.0,      # 부드러움(0=끔)
    grain=0.011,   # 입자 표준편차
    gsize=9000,    # 입자 크기 기준(클수록 작은 입자)
)

def apply(x, p=None, strength=1.0):
    """x: float32 RGB 0~1. strength 0~1: 효과량 전체 배율(0=원본 그대로)."""
    q = {**DEFAULT, **(p or {})}; s_ = float(strength)
    if s_ <= 0: return x
    h, w = x.shape[:2]; s = max(h, w); x = x.astype('f4')
    if q['soft']:
        low = np.stack([blur(x[..., i], max(s / 3600, 0.6)) for i in range(3)], -1)
        x = x + (low - x) * q['soft'] * 1.6 * s_
    # halation: 아주 밝은 곳 둘레만 붉은 주황으로 번짐(넓은 흰 면은 물들이지 않음)
    lum = x @ np.array([0.299, 0.587, 0.114], 'f4')
    t = np.clip((lum - 0.78) / 0.20, 0, 1); src = (t * t * (3 - 2 * t)).astype('f4')
    glow = 0.65 * blur(src, s / 400) + 0.35 * blur(src, s / 110)
    ring = np.clip(glow * 2.5, 0, 1) * (1 - src)
    tint = np.array([1.0, 0.36, 0.12], 'f4')
    x = 1 - (1 - x) * (1 - np.clip(ring[..., None] * tint * q['hal'] * s_, 0, 1))
    # 매트 검정 + 하이라이트 눌림
    k = 0.75; white = 1 - (1 - q['white']) * s_
    over = np.clip(x - k, 0, None) / (1 - k)
    x = np.where(x > k, k + (white - k) * (1 - np.exp(-1.4 * over)) / (1 - np.exp(-1.4)), x)
    x = x + q['black'] * s_ * np.clip(1 - x / 0.5, 0, 1) ** 2
    # 입자: 휘도 입자 + 아주 약한 색 입자, 중간톤에서 가장 강함
    r = np.random.RandomState(7); sg = max(s / q['gsize'], 0.55)
    def noise():
        n = blur(r.randn(h, w).astype('f4'), sg); return n / (n.std() + 1e-6)
    mono = noise(); l2 = np.clip(x.mean(2), 0, 1)
    amp = q['grain'] * s_ * (0.22 + 0.78 * 4 * l2 * (1 - l2))
    n = np.stack([mono * 0.95 + noise() * 0.2 for _ in range(3)], -1)
    return np.clip(x + n * amp[..., None], 0, 1)
