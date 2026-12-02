# -*- coding: utf-8 -*-
"""
封面生成器（通用版 · 四角大字 · 原色无滤镜）
=================================================
用法:
    python3 make_cover.py --src <原视频> --title 努力温饱 --work <工作目录>
                          [--time auto] [--crop auto] [--layout auto] [--retouch 0]

滤镜：2026-12-02 起默认 **不加**（用户定：源片已美颜，滤镜会把肤色压暗压黄）。
      只有明确传 --filter 才叠加电影感滤镜。

封面来源（2026-12-02 用户定为默认）：先美颜祛斑祛痣，**加字幕之前**从
    「美颜无字幕」中间片截帧；禁止从带字幕的最终成片抽封面。
    源片已经祛斑祛痣，封面不再做任何祛斑祛痣：默认 --retouch 0（两个处理都跳过）。
    只有源片未美颜时才手动给 --retouch >0；100 禁止用于美颜素材（会做成鬼脸）。

流程:
    1) 自动选帧：从视频中挑一帧人物清晰、面部在画面上部的画面
       （无 cv2/mediapipe，用「锐度 + 上部肤色集中度 + 眼部睁开度」打分）
       然后自动裁成 3:4 (1080x1440)。从视频截取的封面帧不做水平翻转。
    2) 频率分离祛斑 + 祛痣（仅当 --retouch >0）：默认 0，完全跳过两个处理，
       封面直接用已美颜的源帧；手动开启时才提亮暗斑并清掉脸颊/下巴的离散斑点与痣，
       高频毛孔纹理原样保留，不手绘、不磨皮、不改五官
       （100 会在美颜后素材上叠加过度，把脸做成「鬼脸」，禁止用于成片抽帧）
    3) 底图：默认原色直出，不调色（--filter 才加电影感滤镜：低饱和 / 阴影偏青高光偏暖 /
       S 曲线 / 轻暗角 / 细颗粒，只作用底图）
    4) 标题文字：Aa研宋，金色 #EBC350 + 黑色描边 12px + 60% 黑阴影（偏移 3,14）

排版（--layout auto 会按字数自动选）：
    ≤4 字且无副标题  四角（左上 / 右上 / 左下 / 右下）—— 已验证的默认样式
    >4 字 或 有副标题  底部排版：**所有行等宽，左右同时贴齐 40px 边距**，
                        字号在塞得下的前提下尽量放大铺满画面宽度，
                        短行用字距拉伸到与最长行同宽
    vertical  单列竖排（右侧起排，适合诗句式标题）

输出:
    <work>/封面_<title>_四角大字_高级滤镜.png   (PNG)
    <work>/封面_<title>.jpg                   (JPEG，供 attached_pic 嵌入)
    <work>/封面选帧.txt                        (记录选中的时间点，便于人工微调)
"""
import argparse, os, subprocess, sys
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops

def _resolve_font():
    """字体查找顺序：skill 内置 assets → 系统安装 → 常见系统宋体回退。"""
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(here, '..', 'assets', 'Aa研宋.ttf'),
        os.path.expanduser('~/Library/Fonts/Aa研宋.ttf'),
        '/System/Library/Fonts/Songti.ttc',
        '/System/Library/Fonts/STSong.ttc',
    ]
    for p in candidates:
        if os.path.exists(p):
            return os.path.abspath(p)
    return candidates[0]


FONT_PATH = _resolve_font()
W, H = 1080, 1440
YY, XX = np.mgrid[0:H, 0:W]          # 共用坐标网格（原在两个函数里各算一次）

INK_GOLD = (235, 195, 80)     # 主标题：黄色（金调）
INK_WHITE = (255, 255, 255)   # 副标题：白色
OUTLINE = (0, 0, 0)
SHADOW_ALPHA = 0.60
SHADOW_OFFSET = (3, 14)
SW = 12               # 330px 字号下的描边宽度（其它字号按比例缩放，见 _stroke_for）
MARGIN = 40          # 3:4 画面自身边距（四边对称留白）

# 底部排版（>4 字 / 带副标题）参数
MIN_SUB_SIZE = 48    # 副标题最小可读字号，低于此改为两行
ROW_GAP = 0.10       # 行内基准字距 = 字号 × 此系数
LINE_GAP = 0.18      # 主副两组间距 = 上方字号 × 此系数
BOTTOM_SHADE = 0.50  # 底部渐变压暗最大不透明度（提升白字可读性）
BOTTOM_SHADE_H = 340 # 渐变高度（px）

# 字数 -> 字号（px）。字越多单字越小，保证不抢主体、不糊成一团。
SIZE_BY_COUNT = {1: 380, 2: 350, 3: 330, 4: 330, 5: 285, 6: 255, 7: 230, 8: 205}


def auto_size(n):
    if n <= 0:
        return 330
    if n in SIZE_BY_COUNT:
        return SIZE_BY_COUNT[n]
    return max(160, 205 - (n - 8) * 15)


# ---------------------------------------------------------------- 自动选帧
def _skin_mask(rgb):
    """经典肤色判据：R 最高且显著高于 G，G 显著高于 B。"""
    r = rgb[..., 0].astype(np.int16)
    g = rgb[..., 1].astype(np.int16)
    b = rgb[..., 2].astype(np.int16)
    mx = rgb.max(axis=-1).astype(np.int16)
    mn = rgb.min(axis=-1).astype(np.int16)
    return (r > 95) & (g > 40) & (b > 20) & ((mx - mn) > 15) & \
           (np.abs(r - g) > 15) & (r > g) & (g > b)


def _sharpness(gray):
    """拉普拉斯方差：越大越锐利（未模糊）。"""
    g = gray.astype(np.float32)
    lap = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
    return float(lap.var())


def _eye_open_score(gray_face):
    """眼部区域睁开度：眼部横向条带内的亮暗对比。闭眼时对比低、张嘴说话时也偏低。"""
    h, w = gray_face.shape
    band = gray_face[int(h * 0.30):int(h * 0.50), int(w * 0.18):int(w * 0.82)]
    if band.size == 0:
        return 0.0
    p10, p90 = np.percentile(band, [10, 90])
    return float((p90 - p10) / 255.0)


def pick_frame(src, work, samples=60, margin=0.06, topk=5):
    """均匀采样打分，挑出人物清晰的一帧。"""
    tmp = os.path.join(work, '_cand')
    os.makedirs(tmp, exist_ok=True)
    dur = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                           '-of', 'csv=p=0', src], capture_output=True, text=True).stdout.strip()
    dur = float(dur) if dur else 0.0
    if dur <= 0:
        raise SystemExit('无法获取视频时长')
    ts = np.linspace(margin * dur, (1 - margin) * dur, samples)

    # 抽帧并行：60 次独立 ffmpeg 调用互不依赖，逐字节结果一致（已验证）。
    def grab(item):
        i, t = item
        p = os.path.join(tmp, f'c{i:03d}.jpg')
        r = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', f'{t:.3f}', '-i', src,
                            '-frames:v', '1', '-q:v', '2', p], capture_output=True)
        return p if r.returncode == 0 and os.path.exists(p) else None

    with ThreadPoolExecutor(max_workers=8) as ex:
        paths = list(ex.map(grab, enumerate(ts)))

    cands = []
    for i, t in enumerate(ts):
        p = paths[i]
        if p is None:
            continue
        im = Image.open(p).convert('RGB')
        sm = im.resize((270, 480), Image.BILINEAR)
        a = np.asarray(sm)
        skin = _skin_mask(a)
        frac = skin.mean()
        if frac < 0.03 or frac > 0.75:
            continue
        ys, xs = np.where(skin)
        if len(ys) == 0:
            continue
        bbox_area = ((ys.max() - ys.min() + 1) * (xs.max() - xs.min() + 1)) / skin.size
        gray = np.asarray(sm.convert('L')).astype(np.float32)
        sharp = _sharpness(gray)
        upper = skin[:160].mean()
        centre = skin[80:260, 60:210].mean()
        y0, y1 = ys.min(), max(ys.min() + 20, ys.max())
        x0, x1 = xs.min(), max(xs.min() + 20, xs.max())
        face_region = gray[y0:y1, x0:x1]
        eye = _eye_open_score(face_region) if face_region.size else 0.0
        # 极端大特写（脸几乎占满整幅）才轻微降权；本账号本来就是特写口播风格。
        tight_penalty = 1.0 / max(bbox_area / 0.88, 1.0) if bbox_area > 0.88 else 1.0
        score = sharp * (upper ** 2) * max(centre, 1e-3) * tight_penalty * (0.6 + eye)
        cands.append((score, t, p, bbox_area))
    if not cands:
        raise SystemExit('未找到合适帧')
    cands.sort(reverse=True)
    try:
        thumbs = [Image.open(c[2]).convert('RGB').resize((270, 480)) for c in cands[:topk]]
        sheet = Image.new('RGB', (270 * len(thumbs), 480), (0, 0, 0))
        for i, th in enumerate(thumbs):
            sheet.paste(th, (270 * i, 0))
        sheet.save(os.path.join(work, '封面候选帧.jpg'), quality=88)
    except Exception:
        pass
    return cands[0][2], cands[0][1], cands[:topk]


def auto_crop(img):
    """从任意画幅裁出 3:4：横向居中，纵向保留上 7.8% 起始（人物在画面上部）。"""
    w, h = img.size
    if w / h > 0.75:
        ch, cw = h, int(round(h * 0.75))
    else:
        cw, ch = w, int(round(w / 0.75))
    left = (w - cw) // 2
    top = int(round(h * 0.078))
    if top + ch > h:
        top = max(0, h - ch)
    return img.crop((left, top, left + cw, top + ch))


# ---------------------------------------------------------------- 图像处理
def frequency_sep_retouch(img, strength=100):
    """只提亮局部暗斑，保留全部高频纹理；不手绘、不磨皮、不改变五官。

    strength: 0-100 档位。80 = 旧版效果（系数 0.85），100 = 默认（系数 1.0625）。
    """
    k = 0.85 * (strength / 80.0)
    ceil_ = 26.0 * (strength / 80.0)
    a = np.asarray(img).astype(np.float32)
    lo = np.asarray(img.filter(ImageFilter.GaussianBlur(3))).astype(np.float32)
    bg = np.asarray(img.filter(ImageFilter.GaussianBlur(15))).astype(np.float32)
    resp = bg - lo
    lum = a.mean(axis=2)
    spot = np.clip((resp - 7.0) * k, 0, ceil_).mean(axis=2)
    yy, xx = YY, XX
    cx, cy = 540, 640
    ex, ey = 330, 520
    e = ((xx - cx) / ex) ** 2 + ((yy - cy) / ey) ** 2
    face = np.clip((1.0 - e) * 3.0, 0, 1)
    skin = face * np.clip((lum - 95) / 45, 0, 1)
    delta = spot * skin
    delta_img = Image.fromarray(np.clip(delta, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2))
    delta = np.asarray(delta_img).astype(np.float32)
    out = np.clip(a + delta[..., None], 0, 255).astype(np.uint8)
    return Image.fromarray(out)


def remove_spots_moles(img, strength=100):
    """清掉脸颊/下巴的离散斑点与痣，保留毛孔纹理，不动眼鼻唇。

    用「局部最亮邻域」作肤色参考，只把低于参考的低频凹陷提亮；
    高频细节（毛孔/肤质）不加改动。区域按 1080x1440 特写口播画幅标定。
    """
    k = max(0.0, min(1.5, strength / 100.0))
    if k <= 0:
        return img
    a = np.asarray(img).astype(np.float32)
    lo = np.asarray(img.filter(ImageFilter.GaussianBlur(2))).astype(np.float32).mean(axis=2)
    ref = np.asarray(img.convert('L').filter(ImageFilter.MaxFilter(15))).astype(np.float32)
    dip = ref - lo
    region = np.zeros((H, W), np.float32)
    for cx, cy, rx, ry in [(345, 875, 155, 235), (735, 875, 155, 235),
                           (540, 1130, 200, 95)]:
        region = np.maximum(region, np.clip(
            (1 - ((XX - cx) / rx) ** 2 - ((YY - cy) / ry) ** 2) * 2.2, 0, 1))
    lum = a.mean(axis=2)
    skin = (a[..., 0] > a[..., 1] + 5) & (a[..., 1] > a[..., 2] + 1) & (lum > 60)
    spot = np.clip((dip - 4.0) / 8.0, 0, 1)
    w = region * skin * spot
    w = np.asarray(Image.fromarray((np.clip(w, 0, 1) * 255).astype(np.uint8))
                   .filter(ImageFilter.GaussianBlur(3))).astype(np.float32) / 255.0
    delta = (np.clip(dip - 1.0, 0, 50.0 * k) * w)[..., None]
    return Image.fromarray(np.clip(a + delta, 0, 255).astype(np.uint8))


def cinematic(img):
    """电影感高级滤镜：只作用于底图，不影响文字层。"""
    a = np.asarray(img).astype(np.float32) / 255.0
    l = a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114
    a = l[..., None] + (a - l[..., None]) * 0.82
    shadow = np.clip((0.55 - l) * 2.0, 0, 1)[..., None]
    high = np.clip((l - 0.5) * 2.0, 0, 1)[..., None]
    a[..., 0] += high[..., 0] * 0.035 - shadow[..., 0] * 0.018
    a[..., 1] += high[..., 0] * 0.010
    a[..., 2] += shadow[..., 0] * 0.050 - high[..., 0] * 0.025
    a = np.clip(a, 0, 1)
    a = a + 0.14 * (a - 0.5) * (1 - np.abs(2 * a - 1))
    d = np.sqrt(((XX - W / 2) / (W / 2)) ** 2 + ((YY - H / 2) / (H / 2)) ** 2)
    a *= np.clip(1 - d * 0.28, 0.72, 1.0)[..., None]
    a += np.random.default_rng(42).normal(0, 0.008, a.shape)
    return Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))


def extract_frame(src, t, out_png):
    if src.lower().split('.')[-1] in ('png', 'jpg', 'jpeg', 'webp', 'bmp'):
        Image.open(src).convert('RGB').save(out_png)
        return out_png
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', str(t), '-i', src,
                    '-frames:v', '1', out_png], check=True)
    return out_png


# ---------------------------------------------------------------- 排版引擎
def _stroke_for(size):
    """描边宽度随字号缩放：330px 用 12px，按比例。"""
    return max(3, int(round(size * 12.0 / 330.0)))


@lru_cache(maxsize=512)
def get_font(size):
    """字体对象缓存：二分搜索会对同一字号反复取字体，避免重复读盘。"""
    return ImageFont.truetype(FONT_PATH, size)


@lru_cache(maxsize=20000)
def ink_bounds(ch, font, size, stroke=None):
    """测量单字墨迹边界（含描边），相对字形左上角的偏移。

    stroke 默认取实际绘制用的描边宽度（_stroke_for(size)），保证测量与绘制一致。
    字体对象和测量结果都缓存——同字同号只测一次。
    """
    sw = _stroke_for(size) if stroke is None else stroke
    m = Image.new('L', (size * 3, size * 3), 0)
    dd = ImageDraw.Draw(m)
    dd.text((size, size), ch, font=font, fill=255, stroke_width=sw, stroke_fill=255)
    bb = m.getbbox()
    return bb[0] - size, bb[2] - size, bb[1] - size, bb[3] - size


def _row(chars, bounds, size, gap):
    """一行字的水平排布：返回 [(ch, x, ink_w, ink_h)]，整体水平居中。"""
    items = [(ch,) + bounds[ch] for ch in chars]
    total = sum(it[2] - it[1] for it in items) + gap * (len(items) - 1)
    x = (W - total) / 2.0
    out = []
    for ch, ix0, ix1, iy0, iy1 in items:
        out.append((ch, x - ix0, ix1 - ix0, iy1 - iy0))
        x += (ix1 - ix0) + gap
    return out


def layout_corners(chars, bounds, size):
    """四角：左上 / 右上 / 左下 / 右下（4 字默认样式）。"""
    out = []
    for ch, corner in zip(chars, ['tl', 'tr', 'bl', 'br']):
        ix0, ix1, iy0, iy1 = bounds[ch]
        if corner == 'tl':
            x, y = MARGIN - ix0, MARGIN - iy0
        elif corner == 'tr':
            x, y = (W - MARGIN) - ix1, MARGIN - iy0
        elif corner == 'bl':
            x, y = MARGIN - ix0, (H - MARGIN) - iy1
        else:
            x, y = (W - MARGIN) - ix1, (H - MARGIN) - iy1
        out.append((ch, x, y))
    return out


def layout_diagonal(chars, bounds, size):
    """对角：左上 + 右下（2 字）。"""
    res = []
    for ch, corner in zip(chars, ['tl', 'br']):
        ix0, ix1, iy0, iy1 = bounds[ch]
        if corner == 'tl':
            x, y = MARGIN - ix0, MARGIN - iy0
        else:
            x, y = (W - MARGIN) - ix1, (H - MARGIN) - iy1
        res.append((ch, x, y))
    return res


def _edge_row(row_chars, bounds, top):
    """沿上边/下边排布：首字贴起点、末字贴终点，中间字在剩余空间内均分（按墨迹中心）。"""
    spans = [(ch,) + bounds[ch] for ch in row_chars]
    n = len(spans)
    y_top = MARGIN if top else None

    def place(ch, ix0, ix1, iy0, iy1, L):
        y = (MARGIN - iy0) if top else ((H - MARGIN) - iy1)
        return (ch, L - ix0, y)

    if n == 1:
        ch, ix0, ix1, iy0, iy1 = spans[0]
        L = (W - (ix1 - ix0)) / 2.0
        return [place(ch, ix0, ix1, iy0, iy1, L)]

    out = []
    ch, ix0, ix1, iy0, iy1 = spans[0]
    first_R = MARGIN + (ix1 - ix0)
    out.append(place(ch, ix0, ix1, iy0, iy1, MARGIN))

    ch, ix0, ix1, iy0, iy1 = spans[-1]
    last_L = W - MARGIN - (ix1 - ix0)
    out.append(place(ch, ix0, ix1, iy0, iy1, last_L))

    mids = spans[1:-1]
    lo, hi = first_R, last_L
    k = len(mids)
    for j, (ch, ix0, ix1, iy0, iy1) in enumerate(mids):
        centre = lo + (hi - lo) * (j + 1) / (k + 1)
        L = centre - (ix1 - ix0) / 2.0
        out.append(place(ch, ix0, ix1, iy0, iy1, L))
    return out


def _edge_col(col_chars, bounds, right):
    """沿左边/右边竖排：垂直方向均分。"""
    out = []
    n = len(col_chars)
    for j, ch in enumerate(col_chars):
        ix0, ix1, iy0, iy1 = bounds[ch]
        if n == 1:
            T = (H - (iy1 - iy0)) / 2.0
        else:
            T = MARGIN + (H - 2 * MARGIN) * (j + 0.5) / n
        L = (W - MARGIN) - (ix1 - ix0) if right else MARGIN
        out.append((ch, L - ix0, T - iy0))
    return out


def layout_ring(chars, bounds, size):
    """环绕：上 a 个 + 右 b 个 + 下 a 个 + 左 b 个（上/下含左右两角），左右列垂直均分。

    6 字 -> 上二 + 右中 + 下二 + 左中
    8 字 -> 上三 + 右中 + 下三 + 左中
    """
    n = len(chars)
    a = max(2, (n - 2) // 2)          # 上/下各 a 个
    b = max(1, (n - 2 * a) // 2)      # 左/右各 b 个

    # 按阅读顺序分配：上边(左→右) → 左边 → 右边 → 下边(左→右)
    # 这样「努力才有饭吃」读起来就是 努力 | 才有 | 吃饭，不会被打乱
    top_chars = chars[:a]
    left_chars = chars[a:a + b]
    right_chars = chars[a + b:a + 2 * b]
    bot_chars = chars[a + 2 * b:]

    res = []
    res += _edge_row(top_chars, bounds, True)
    res += _edge_col(left_chars, bounds, False)
    res += _edge_col(right_chars, bounds, True)
    res += _edge_row(bot_chars, bounds, False)
    return res


def layout_pyramid(chars, bounds, size):
    """梯形：上多下少（倒三角更稳）。5/7 字两行，≥9 字三行。"""
    n = len(chars)
    if n <= 8:
        nrows = 2
    elif n <= 12:
        nrows = 3
    else:
        nrows = 4
    base = n // nrows
    counts = [base] * nrows
    for i in range(n - base * nrows):
        counts[i] += 1
    gap = int(size * 0.12)

    rows = []
    i = 0
    for c in counts:
        rows.append(chars[i:i + c])
        i += c

    heights = []
    for r in rows:
        heights.append(max(bounds[ch][3] - bounds[ch][2] for ch in r))

    top_y, bot_y = MARGIN, H - MARGIN
    if nrows == 1:
        ys = [top_y]
    else:
        avail = bot_y - top_y - sum(heights)
        gap_y = max(0, avail) // (nrows - 1)
        ys, y = [], top_y
        for k in range(nrows):
            ys.append(y)
            y += heights[k] + gap_y

    res = []
    for r, y0 in zip(rows, ys):
        for ch, x, w, h in _row(r, bounds, size, gap):
            res.append((ch, x, y0 - bounds[ch][2]))
    return res


def layout_vertical(chars, bounds, size):
    """单列竖排：右侧起排（传统竖排从右向左），自上而下紧凑排列。"""
    res = []
    y = MARGIN
    for ch in chars:
        ix0, ix1, iy0, iy1 = bounds[ch]
        res.append((ch, (W - MARGIN) - ix1, y - iy0))
        y += (iy1 - iy0) + int(size * 0.06)
    return res


# ------------------------------------------------- 底部排版（>4 字 / 带副标题）
# 核心规则：所有行等宽，左右同时贴齐画面边距（左右对齐），
#            字号在「能塞进这一行」的前提下尽量放大铺满画面宽度。
TRACK_MAX = 0.55       # 行内额外字距上限（× 字号）：把短行拉到与最长行等宽
SUB_TRACK_MAX = 0.90   # 副标题额外字距上限（× 副标题字号）
SUB_RATIO_MAX = 0.75   # 副标题字号 / 主标题字号 上限（保持主次层级）


def _measure(chars, size):
    """给定字号下每个字的墨迹边界（含描边），与实际绘制一致。"""
    f = get_font(size)
    return {ch: ink_bounds(ch, f, size) for ch in chars}


def _ink_sum(chars, bounds):
    """一行字去掉字距后的墨迹总宽。"""
    return sum(bounds[ch][1] - bounds[ch][0] for ch in chars)


def _row_width(chars, bounds, gap):
    """一行字的实际宽度（含字距）。"""
    if not chars:
        return 0.0
    return _ink_sum(chars, bounds) + gap * (len(chars) - 1)


def _max_size_for_width(chars, target, hi=520, lo=20):
    """二分求「自然行宽 <= target」的最大字号（即这一行能放到的最大字）。"""
    def ok(s):
        b = _measure(chars, s)
        return _row_width(chars, b, s * ROW_GAP) <= target
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if ok(mid):
            lo = mid
        else:
            hi = mid - 1
    return lo


def split_rows(chars, size, avail, max_rows=2):
    """按宽度贪心切行；行数超过 max_rows 时改为均衡拆分。"""
    b = _measure(chars, size)
    gap = size * ROW_GAP
    rows, cur, cur_w = [], [], 0.0
    for ch in chars:
        w = b[ch][1] - b[ch][0]
        add = w if not cur else w + gap
        if cur and cur_w + add > avail:
            rows.append(cur)
            cur, cur_w = [ch], w
        else:
            cur.append(ch)
            cur_w += add
    if cur:
        rows.append(cur)
    if len(rows) <= max_rows:
        return rows
    per = (len(chars) + max_rows - 1) // max_rows
    return [chars[i:i + per] for i in range(0, len(chars), per)][:max_rows]


def _align_gap(chars, bounds, size, target, track_max=TRACK_MAX):
    """求「行宽正好等于 target」所需的字距；超出可接受上限返回 None。"""
    n = len(chars)
    if n < 2:
        return None
    base = size * ROW_GAP
    extra = (target - _row_width(chars, bounds, base)) / (n - 1)
    if extra < 0:
        extra = 0.0
    if extra > track_max * size:
        return None
    return base + extra


def build_bottom_specs(main_chars, sub_chars, size_override=0, sub_size_override=0):
    """底部排版规格：所有行等宽对齐、字号尽量放大。

    返回 (specs, note)
      specs: [(chars, size, color, gap, bounds, group, align)]
             group: 0=主标题 1=副标题；align: 'flush' 左右贴齐 / 'center' 居中
      note : 无法等宽时的提示（无问题为空串）
    """
    avail = W - 2 * MARGIN
    T = float(avail)
    specs, note = [], ''

    # ---------------- 主标题：先试一行（放大到铺满宽度），太小则拆两行
    if size_override > 0:
        ms = size_override
        main_rows = split_rows(main_chars, ms, avail, max_rows=1)
    else:
        ms = _max_size_for_width(main_chars, T)
        main_rows = [main_chars]
        if ms < 150 and len(main_chars) > 4:
            per = (len(main_chars) + 1) // 2
            main_rows = [main_chars[:per], main_chars[per:]]
            ms = min(_max_size_for_width(r, T) for r in main_rows)
    b_main = _measure([c for r in main_rows for c in r], ms)
    for r in main_rows:
        gap = _align_gap(r, b_main, ms, T)
        if gap is None:
            specs.append((r, ms, INK_GOLD, ms * ROW_GAP, b_main, 0, 'center'))
            note = note or '主标题各行字数不一致，无法等宽，该行已居中'
        else:
            specs.append((r, ms, INK_GOLD, gap, b_main, 0, 'flush'))

    # ---------------- 副标题：白色，排在主标题下方，同样等宽
    if sub_chars:
        if sub_size_override > 0:
            ss = sub_size_override
            sub_rows = split_rows(sub_chars, ss, avail, max_rows=1)
        else:
            ss_max = _max_size_for_width(sub_chars, T)
            cap = int(ms * SUB_RATIO_MAX)
            ss = min(ss_max, max(cap, MIN_SUB_SIZE))
            sub_rows = [sub_chars]
            if ss < MIN_SUB_SIZE:
                sub_rows = split_rows(sub_chars, ss, avail, max_rows=2)
        b_sub = _measure([c for r in sub_rows for c in r], ss)
        for r in sub_rows:
            gap = _align_gap(r, b_sub, ss, T, track_max=SUB_TRACK_MAX)
            if gap is None:
                specs.append((r, ss, INK_WHITE, ss * ROW_GAP, b_sub, 1, 'center'))
                note = note or '副标题字数少于主标题，无法等宽，已居中'
            else:
                specs.append((r, ss, INK_WHITE, gap, b_sub, 1, 'flush'))
    return specs, note


def layout_bottom(specs):
    """按规格堆叠文字行，整体贴画面底部；等宽行左右同时贴齐边距。

    返回 placements [(ch, x, y, color, size)]，y 为绘制坐标（已含墨迹偏移）。
    """
    heights = []
    for chars, size, color, gap, b, group, align in specs:
        heights.append(max(b[ch][3] - b[ch][2] for ch in chars))   # iy1 - iy0 = 墨迹高

    # 行间距：组内 0.26×字号，组间 LINE_GAP×上方字号
    vgaps = []
    for i in range(1, len(specs)):
        prev, cur = specs[i - 1], specs[i]
        vgaps.append(int(prev[1] * (LINE_GAP if cur[5] != prev[5] else 0.26)))

    total = sum(heights) + sum(vgaps)
    y = (H - MARGIN) - total
    placements = []
    for i, (chars, size, color, gap, b, group, align) in enumerate(specs):
        if i > 0:
            y += vgaps[i - 1]
        w = _row_width(chars, b, gap)
        x = MARGIN if align == 'flush' else (W - w) / 2.0
        for ch in chars:
            placements.append((ch, x - b[ch][0], y - b[ch][2], color, size))
            x += (b[ch][1] - b[ch][0]) + gap
        y += heights[i]
    return placements


def choose_layout(n, mode):
    if mode != 'auto':
        return mode
    if n == 1:
        return 'pyramid'
    if n == 2:
        return 'diagonal'
    if n == 3:
        return 'pyramid'
    if n == 4:
        return 'corners'
    return 'bottom'          # >4 字：排到画面底部


LAYOUTS = {
    'corners': layout_corners,
    'diagonal': layout_diagonal,
    'ring': layout_ring,
    'pyramid': layout_pyramid,
    'vertical': layout_vertical,
}


def build_placements(chars, size, mode):
    font = get_font(size)
    bounds = {ch: ink_bounds(ch, font, size) for ch in chars}
    lay = choose_layout(len(chars), mode)
    if lay not in LAYOUTS:
        raise SystemExit(f'未知排版模式: {lay}')
    placements = LAYOUTS[lay](chars, bounds, size)
    return lay, placements, bounds


def check_placements(placements, bounds):
    """返回问题列表：出框 / 互相重叠。placements 元素为 (ch, x, y) 或 (ch, x, y, color, size)。

    bounds 可以是 {ch: (ix0,ix1,iy0,iy1)}，也可以是 {(color,size,ch): (...)}。
    """
    problems = []
    boxes = []
    for p in placements:
        ch, x, y = p[0], p[1], p[2]
        color = p[3] if len(p) > 3 else INK_GOLD
        sz = p[4] if len(p) > 4 else None
        b = bounds.get((color, sz, ch)) if sz is not None else None
        if b is None:
            b = bounds.get(ch)
        if b is None:
            continue
        ix0, ix1, iy0, iy1 = b
        boxes.append((ch, x + ix0, y + iy0, x + ix1, y + iy1))
        if (x + ix0 < MARGIN - 0.5 or y + iy0 < MARGIN - 0.5
                or x + ix1 > W - MARGIN + 0.5 or y + iy1 > H - MARGIN + 0.5):
            problems.append(f'{ch} 出框')
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            if a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4]:
                problems.append(f'{a[0]}与{b[0]}重叠')
    return problems


def draw_text_layer(canvas, placements, size):
    """绘制文字层。placements 元素 (ch, x, y, color, size)，按 (color, size) 分组渲染。"""
    groups = {}
    for p in placements:
        ch, x, y = p[0], p[1], p[2]
        color = p[3] if len(p) > 3 else INK_GOLD
        sz = p[4] if len(p) > 4 else size
        groups.setdefault((color, sz), []).append((ch, x, y))

    for (color, sz), items in groups.items():
        f = get_font(sz)
        sw = _stroke_for(sz)
        mask = Image.new('L', (W, H), 0)
        d = ImageDraw.Draw(mask)
        for ch, x, y in items:
            d.text((x, y), ch, font=f, fill=255, stroke_width=sw, stroke_fill=255)
        blur = int(round(sz * 0.05))
        off = (max(2, int(round(3 * sz / 330.0))), max(6, int(round(14 * sz / 330.0))))
        shadow = ImageChops.offset(mask.filter(ImageFilter.GaussianBlur(blur)), *off)
        shadow = shadow.point(lambda v: int(v * SHADOW_ALPHA))
        canvas.paste(Image.new('RGB', (W, H), (0, 0, 0)), (0, 0), shadow)
        canvas.paste(Image.new('RGB', (W, H), OUTLINE), (0, 0), mask)
        fd = ImageDraw.Draw(canvas)
        for ch, x, y in items:
            fd.text((x, y), ch, font=f, fill=color)
    return canvas


def bottom_shade(canvas):
    """底部渐变压暗，保证贴底的白字/黄字在任何画面上都可读。只作用底图。"""
    a = np.asarray(canvas).astype(np.float32)
    yy = np.arange(H)
    t = np.clip((yy - (H - BOTTOM_SHADE_H)) / BOTTOM_SHADE_H, 0, 1) ** 1.6
    k = (1.0 - t * BOTTOM_SHADE)[:, None, None]
    return Image.fromarray((np.clip(a * k, 0, 255)).astype(np.uint8))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', required=True)
    ap.add_argument('--title', required=True, help='主标题（黄色）')
    ap.add_argument('--subtitle', default='', help='副标题（白色），排在主标题下方')
    ap.add_argument('--work', required=True)
    ap.add_argument('--time', default='auto', help='抽帧时间点，auto=自动选帧')
    ap.add_argument('--crop', default='auto', help='裁剪区 left,top,right,bottom，auto=自动')
    ap.add_argument('--layout', default='auto',
                    help='auto/corners/diagonal/ring/pyramid/vertical/bottom')
    ap.add_argument('--retouch', type=int, default=0, help='封面祛斑祛痣强度 0-100（默认 0 = 完全跳过；源片未美颜时才手动开；100 禁止用于美颜素材）')
    ap.add_argument('--filter', action='store_true', help='加电影感滤镜（默认不加；用户明确要时才开）')
    ap.add_argument('--no-filter', action='store_true', help=argparse.SUPPRESS)  # 兼容旧调用，默认已无滤镜
    ap.add_argument('--size', type=int, default=0, help='强制主标题字号，0=按字数自动')
    ap.add_argument('--sub-size', type=int, default=0, help='强制副标题字号，0=自动')
    args = ap.parse_args()

    work = os.path.abspath(args.work)
    os.makedirs(work, exist_ok=True)
    chars = [c for c in args.title if not c.isspace()]
    sub_chars = [c for c in args.subtitle if not c.isspace()]
    if not chars:
        raise SystemExit('标题为空')

    # 1) 选帧 + 裁切
    is_image = args.src.lower().split('.')[-1] in ('png', 'jpg', 'jpeg', 'webp', 'bmp')
    if is_image:
        t = 0.0
        raw = extract_frame(args.src, t, os.path.join(work, 'orig_frame.png'))
    elif args.time == 'auto':
        print('自动选帧中…')
        raw, t, cands = pick_frame(args.src, work)
        print(f'  选中时间点 t={t:.2f}s')
        print('  候选（可指定 --time 覆盖）：' + ', '.join(f'{c[1]:.1f}s' for c in cands))
    else:
        t = float(args.time)
        raw = extract_frame(args.src, t, os.path.join(work, 'orig_frame.png'))
    src = Image.open(raw).convert('RGB')

    if args.crop == 'auto':
        cropped = auto_crop(src)
    else:
        l, tp, r, b = [int(v) for v in args.crop.split(',')]
        cropped = src.crop((l, tp, r, b))
    base = cropped.resize((W, H), Image.LANCZOS)

    # 2) 频率分离祛斑 + 电影感滤镜（中间结果不再写盘，省两次 1.8MB PNG 编码）
    retouched = frequency_sep_retouch(base, strength=args.retouch)
    retouched = remove_spots_moles(retouched, strength=args.retouch)
    canvas = cinematic(retouched) if args.filter else base

    # 3) 文字层
    # 规则：主标题 >4 字 或 带副标题 -> 底部排版（副标题在主标题下方一行）
    use_bottom = args.layout == 'bottom' or (args.layout == 'auto' and (len(chars) > 4 or sub_chars))
    if args.layout == 'auto':
        lay = 'bottom' if use_bottom else choose_layout(len(chars), 'auto')
    else:
        lay = args.layout

    if use_bottom:
        specs, note = build_bottom_specs(chars, sub_chars, args.size, args.sub_size)
        if note:
            print(f'  提示：{note}')
        placements = layout_bottom(specs)
        # 校验用的 bounds 按 (颜色, 字号, 字) 分组，避免主副标题同字时互相覆盖
        cbounds = {}
        for r, size, color, gap, b, group, align in specs:
            for ch in r:
                cbounds[(color, size, ch)] = b[ch]
        bounds = cbounds
        ms = specs[0][1]
        ss = 0
        for r, size, color, gap, b, group, align in specs:
            if group == 1:
                ss = size
        # 对齐检查：等宽行的左右边缘应当一致
        for r, size, color, gap, b, group, align in specs:
            w = _row_width(r, b, gap)
            x0 = MARGIN if align == 'flush' else (W - w) / 2.0
            print(f'  行宽 {w:.0f}px  左 {x0:.0f}  右 {x0 + w:.0f}  {align}'
                  f'  {size}px  {color == INK_GOLD and "主标题" or "副标题"}')
        canvas = bottom_shade(canvas)      # 压暗底部，提升贴底文字可读性
    else:
        size = args.size if args.size > 0 else auto_size(len(chars))
        lay, placements, bounds = build_placements(chars, size, args.layout)
        # 老式 placements（ch,x,y）转成带颜色版
        placements = [(c, x, y, INK_GOLD, size) for c, x, y in placements]
        ss = 0
        if sub_chars:
            raise SystemExit('带副标题时必须使用底部排版（--layout bottom）')

    if use_bottom:
        problems = check_placements(placements, bounds)
        if problems:
            print(f'  警告：仍有排版问题 {problems}')
    else:
        problems = check_placements(placements, bounds)
        while problems and size > 120:
            size = int(size * 0.92)
            lay, pl2, bounds = build_placements(chars, size, args.layout)
            placements = [(c, x, y, INK_GOLD, size) for c, x, y in pl2]
            problems = check_placements(placements, bounds)
        if problems:
            print(f'  警告：仍有排版问题 {problems}')
    main_size = max(p[4] for p in placements)
    print(f'  排版: {lay}  主标题 {main_size}px / {len(chars)}字' +
          (f'  副标题 {ss}px / {len(sub_chars)}字' if ss else ''))
    draw_text_layer(canvas, placements, main_size)

    suffix = '_四角大字_高级滤镜' if lay == 'corners' else f'_{lay}排版_高级滤镜'
    png = os.path.join(work, f'封面_{args.title}{suffix}.png')
    jpg = os.path.join(work, f'封面_{args.title}.jpg')
    canvas.save(png)
    canvas.save(jpg, quality=95)
    with open(os.path.join(work, '封面选帧.txt'), 'w') as f:
        f.write(f'time={t}\nsrc={raw}\ncrop=auto->{cropped.size}\n'
                f'layout={lay}\nmain_size={main_size}\n'
                f'subtitle={args.subtitle}\nsub_size={ss}\n')
    print('saved', png)
    print('saved', jpg)


def size_min_ok(placements, bounds):
    return max(p[4] for p in placements) > 120


if __name__ == '__main__':
    main()