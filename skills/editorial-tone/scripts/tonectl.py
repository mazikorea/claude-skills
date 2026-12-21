"""에디토리얼 톤 단일 실행기. LLM 판단 없이 동작(프로그램·Buddy·저가 모델 공용).
  apply <필터명> <입력폴더|파일> <출력폴더> [--sheet] [--strength 0~1]   확정 필터 적용(원본 해상도) + 비교본
  multi <필터,필터,...> <입력폴더|파일> <출력폴더> [--strength 0~1] [--size 픽셀]   여러 필터 한 번에 적용 + 비교 시트(현상 1회)
  gate  <레퍼런스폴더> [--against <필터명>]              레퍼런스 충분조건 심사 + 기존 톤과 차이
  list                                                    확정 필터 목록
출력 마지막 줄 = JSON 상태(STATUS: READY/NOT_READY/DONE/NEEDS_USER)."""
import sys, os, glob, json, numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
from PIL import Image
import film2
FD = os.path.join(H, '..', 'filters')
EXT = ('.jpg', '.jpeg', '.png', '.heic', '.avif', '.tif', '.tiff', '.dng', '.raf', '.cr2', '.cr3', '.nef', '.arw')

def filters():
    return {json.load(open(f))['name'].split(' ', 2)[-1].lower(): json.load(open(f)) for f in glob.glob(FD + '/*.json') if '.look' not in os.path.basename(f)}

def person_mask_for(x):
    """사람 영역 마스크(0~1, 가장자리 부드럽게). Vision 분할 사용, 실패 시 None(피부 보정 생략)."""
    try:
        import refgate, tempfile
        from PIL import ImageFilter
        s = Image.fromarray((x*255+.5).astype(np.uint8)); s.thumbnail((900, 900)); t = tempfile.mktemp(suffix='.jpg'); s.save(t)
        m = refgate.person_mask(t, s.size); os.remove(t)
        if m is None: return None
        im = Image.fromarray((m*255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(3)).resize((x.shape[1], x.shape[0]), Image.BILINEAR)
        return np.asarray(im, np.float32) / 255
    except Exception: return None

def run_filter(f, x, strength=1.0, pmask=None):
    """필터 모델별 적용: film4(사진 묶음 톤 적합) / film3 / 기존 film2."""
    m = f.get('model')
    if m == 'filmfx':   # 다른 필터(base) 결과 위에 필름 질감 효과(filmfx)를 얹는다. strength는 효과량 배율
        b = filters()[f['base'].lower()]
        return __import__('filmfx').apply(run_filter(b, x, 1.0, pmask), f.get('params'), strength)
    if m == 'film4': return __import__('film4').apply(x, f['params'], strength, True, pmask, f.get('skin'))
    if m == 'adapt2': return __import__('adapt2').apply(x, json.load(open(os.path.join(FD, f['look']))), strength, pmask, tune=f.get('tune'))   # 상황별 종합(adapt2): 레퍼런스를 상황 묶음으로 읽고 사진 상황을 판별
    if m == 'adapt': return __import__('adapt').apply(x, json.load(open(os.path.join(FD, f['look']))), strength, pmask)   # 적응형: 사진마다 상태를 재서 레퍼런스 부위별 목표로
    if m == 'film3': return __import__('film3').apply(x, f['params'])
    return film2.film_arr(x, f['params'])

def multi(names, src, out, strength=None, size=None):
    """여러 필터를 한 번에: 사진 1장을 한 번만 현상해 필터별 결과 + 가로 비교 시트(원본|필터들). 강도 미지정 시 필터의 default_strength(없으면 1)."""
    F = filters(); fs = [(n, F[n.lower()]) for n in names if n.lower() in F]
    if not fs: return dict(STATUS='NEEDS_USER', 이유='확정/후보 필터 없음', 목록=list(F))
    os.makedirs(out, exist_ok=True); done = []
    for p in files_of(src):
        if size: import fit4; exif = None; x = film2.normalize(fit4.load_raw_small(p, size, full=size > 2800))   # 미리보기: 반해상도 현상(빠름)
        else: rgb, exif = film2.load_any(p); x = film2.normalize(rgb)
        base = os.path.splitext(os.path.basename(p))[0]; cells = [('원본', x)]; pm = person_mask_for(x)
        if size: Image.fromarray((x*255+.5).astype(np.uint8)).save(os.path.join(out, f'{base}_원본.jpg'), quality=95, subsampling=0)
        for n, f in fs:
            s = strength if strength is not None else f.get('default_strength', 1.0); y = run_filter(f, x, s, pm); cells.append((f'{n} {s:g}', y))
            Image.fromarray((y*255+.5).astype(np.uint8)).save(os.path.join(out, f'{base}_{n}.jpg'), quality=95, subsampling=0, icc_profile=film2.SRGB_BYTES, **({'exif': exif} if exif else {}))
        from PIL import ImageDraw
        t = [Image.fromarray((z*255+.5).astype(np.uint8)) for _, z in cells]
        for i in t: i.thumbnail((900, 1200))
        S = Image.new('RGB', (t[0].width*len(t), t[0].height+22), 'white'); d = ImageDraw.Draw(S)
        for i, (im, (lab, _)) in enumerate(zip(t, cells)): S.paste(im, (i*t[0].width, 22)); d.text((i*t[0].width+4, 4), lab, fill='black')
        S.save(os.path.join(out, f'비교_{base}.jpg'), quality=90); done.append(base)
    return dict(STATUS='DONE', 처리=done, 출력=out)

def files_of(p):
    if os.path.isfile(p): return [p]
    return sorted(f for f in glob.glob(p + '/*') if f.lower().endswith(EXT))

def apply(name, src, out, sheet, strength=1.0):
    F = filters(); f = F.get(name.lower())
    if not f: return dict(STATUS='NEEDS_USER', 이유=f'확정 필터 없음: {name}', 목록=list(F))
    os.makedirs(out, exist_ok=True); done, thumbs = [], []
    for p in files_of(src):
        rgb, exif = film2.load_any(p); x = film2.normalize(rgb); y = run_filter(f, x, strength, person_mask_for(x) if f.get('skin') else None)
        o = os.path.join(out, os.path.splitext(os.path.basename(p))[0] + f'_{name}.jpg')
        Image.fromarray((y*255+.5).astype(np.uint8)).save(o, quality=95, subsampling=0, icc_profile=film2.SRGB_BYTES, **({'exif': exif} if exif else {}))
        # 화질 검수: 디테일(고주파) 일치도
        a = np.asarray(Image.fromarray((x*255).astype(np.uint8)).convert('L').reduce(4), np.float32); b = np.asarray((Image.fromarray((__import__('film3').apply(x, {**f['params'], 'gr': 0})*255+.5).astype(np.uint8)) if f['params'].get('gr') else Image.open(o)).convert('L').reduce(4), np.float32)  # 입자(gr)는 의도된 노이즈라 디테일 검수에서 제외
        hp = lambda m: m - (np.roll(m,1,0)+np.roll(m,-1,0)+np.roll(m,1,1)+np.roll(m,-1,1))/4
        det = float(np.corrcoef(hp(a).ravel(), hp(b).ravel())[0,1]); done.append(dict(파일=os.path.basename(o), 디테일=round(det,3), 통과=det>=0.95))
        if sheet:
            t = [Image.fromarray((z*255+.5).astype(np.uint8)) for z in (x, y)]
            for i in t: i.thumbnail((1200, 1200))
            s = Image.new('RGB', (t[0].width*2, t[0].height), 'white'); s.paste(t[0], (0,0)); s.paste(t[1], (t[0].width,0))
            s.save(os.path.join(out, '비교_' + os.path.basename(o)), quality=88)
    bad = [d for d in done if not d['통과']]
    return dict(STATUS='DONE' if not bad else 'NEEDS_USER', 처리=len(done), 화질실패=bad, 출력=out)

def gate(ref, against):
    import refgate
    g = refgate.judge(files_of(ref)); r = dict(STATUS=g['판정'], 사용가능=g['사용가능'], 전체=g['전체'], 부족=g['부족'],
        제외=[(x['file'], x['제외이유']) for x in g['장별'] if not x['사용']])
    if against:
        ad = os.path.join(H, '..', 'refsets', against.lower())
        if os.path.isdir(ad):
            c = refgate.compare(refgate.judge(files_of(ad)), g); r['기존톤비교'] = c
            if c['판정'] != '같은 톤': r['STATUS'] = 'NEEDS_USER'; r['질문'] = f'기존 {against} 톤과 다릅니다(차이 {c["톤차이"]}). 기존 유지 / 새 필터로 분리 / 교체 중 선택 필요'
        else: r['기존톤비교'] = f'{against} 기준 레퍼런스 폴더 없음(refsets/{against.lower()})'
    return r

if __name__ == '__main__':
    a = sys.argv[1:]
    if not a or a[0] == 'list': res = dict(STATUS='DONE', 필터={k: v['status'] for k, v in filters().items()})
    elif a[0] == 'multi': res = multi(a[1].split(','), a[2], a[3], float(a[a.index('--strength')+1]) if '--strength' in a else None, int(a[a.index('--size')+1]) if '--size' in a else None)
    elif a[0] == 'apply': res = apply(a[1], a[2], a[3], '--sheet' in a, float(a[a.index('--strength')+1]) if '--strength' in a else 1.0)
    elif a[0] == 'gate': res = gate(a[1], a[a.index('--against')+1] if '--against' in a else None)
    print(json.dumps(res, ensure_ascii=False))
