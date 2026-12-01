# -*- coding: utf-8 -*-
"""
BGM 混音器（通用版 · 侧链闪避 · 无损压低）
=================================================
用法:
    # 1) 素材循环（等功率交叉淡化）
    python3 bgm_mix.py loop --src "<BGM.mp3>" --work <工作目录> --target 40 --fade 2.0

    # 2) EQ 让位 + 混响（产出 eqD_rev.wav）
    python3 bgm_mix.py eq --music <循环音轨.wav> --work <工作目录> --ir <混响IR.wav>

    # 3) 混音（人声 + 侧链闪避后的 BGM）
    python3 bgm_mix.py mix --voice "<纯人声成片.mp4>" --music <工作目录>/eqD_rev.wav \
                          --work <工作目录> --percent 18 --duck 9

原理:
    - 侧链闪避：10ms RMS 包络 -> 门限 -46..-30dB -> 一阶平滑(attack 30ms/release 250ms)
                 -> gain_db = base_db - DUCK * gate
    - 音量档位（默认百分比口径）：
        闪避前音乐电平 = 参考电平 × percent%
        参考电平 ref=voice  = 人声 RMS   （默认；换任何片子都不用重调档）
        参考电平 ref=source = 音乐素材 RMS（字面口径：相对素材原声衰减）
        也可用 --base 直接给绝对 dBFS（会忽略 --percent）
    - 成品：mix = voice + music_out（人声分毫不动）

产出:
    <work>/mix_raw.f32    (float32 交织立体声裸数据)
    <work>/mix_raw.wav    (同内容 WAV)
    诊断输出: 人声/音乐 RMS、语音带掩蔽比(1-4kHz)
"""
import argparse, os, subprocess
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

SR = 48000


def decode(path, dur=None):
    cmd = ['ffmpeg', '-v', 'error']
    if dur:
        cmd += ['-t', str(dur)]
    cmd += ['-i', path, '-map', '0:a:0', '-f', 'f32le', '-acodec', 'pcm_f32le',
            '-ar', str(SR), '-ac', '2', '-']
    out = subprocess.run(cmd, capture_output=True).stdout
    return np.frombuffer(out, dtype=np.float32).reshape(-1, 2)


def rdb(x):
    return 20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-12)


def spec(x):
    mo = x.mean(axis=1)
    FRm, HOP = 2048, 512
    w = sliding_window_view(mo, FRm)[::HOP]
    S = np.abs(np.fft.rfft(w * np.hanning(FRm), axis=1))
    return S, np.fft.rfftfreq(FRm, 1 / SR)


def band_ratio(music, voice):
    """语音活动段内 音乐/人声 在 1-4kHz 的能量比。负值 = 音乐低于人声。"""
    Sv, fv = spec(voice)
    Sm, _ = spec(music)
    n2 = min(len(Sv), len(Sm))
    band = (fv >= 1000) & (fv < 4000)
    vb = Sv[:, band].sum(axis=1)
    act = vb > np.percentile(vb, 55)
    sm_b = Sm[:n2][:, band].sum(axis=1)
    sv_b = Sv[:n2][:, band].sum(axis=1)
    mask = act[:n2]
    return 10 * np.log10((sm_b[mask] ** 2).sum() / max((sv_b[mask] ** 2).sum(), 1e-12))


def cmd_loop(args):
    work = os.path.abspath(args.work)
    os.makedirs(work, exist_ok=True)
    m = decode(args.src)
    lenA = len(m) / SR
    F = args.fade
    FS = int(F * SR)

    # TARGET: 优先用指定值；否则跟随人声成片长度（+1s 余量）；都没有则用素材长度
    if args.target and args.target > 0:
        TARGET = args.target
    elif args.voice and os.path.exists(args.voice):
        TARGET = len(decode(args.voice)) / SR + 1.0
        print(f'跟随人声长度 -> TARGET={TARGET:.3f}s')
    else:
        TARGET = lenA
        print(f'未指定长度，使用素材长度 -> TARGET={TARGET:.3f}s')

    lenB = TARGET - lenA + F
    B = m[:int(lenB * SR)] if lenB > 0 else m[:0]
    if len(B) == 0:
        raise SystemExit(f'素材长度 {lenA:.3f}s 已超过目标长度 {TARGET:.3f}s，无需循环')
    print(f'素材 {lenA:.3f}s  交叉淡化 {F}s  需要 B 段 {lenB:.3f}s  B实际 {len(B)/SR:.3f}s')

    # 等功率交叉淡化循环：A 结尾 -> B(=素材开头)
    nA, nB = len(m), len(B)
    out_len = int(nA - FS + FS + (nB - FS))
    out = np.zeros((out_len, 2), dtype=np.float32)
    i = np.arange(FS)
    co = np.cos(np.pi / 2 * i / FS).astype(np.float32)
    si = np.sin(np.pi / 2 * i / FS).astype(np.float32)
    out[:nA - FS] = m[:nA - FS]
    out[nA - FS:nA] = m[nA - FS:nA] * co[:, None] + B[:FS] * si[:, None]
    out[nA:] = B[FS:]
    out = out[:int(TARGET * SR)]

    # 首尾淡入淡出
    t = np.arange(len(out)) / SR
    fade_in = np.minimum(1.0, np.maximum(0.0, t / 1.0))
    fade_out = np.minimum(1.0, np.maximum(0.0, (TARGET - t) / 1.8))
    out *= (fade_in * fade_out)[:, None]

    raw = os.path.join(work, 'music_loop.f32')
    out.astype(np.float32).tofile(raw)
    wav = os.path.join(work, 'music_loop.wav')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'f32le', '-ar', str(SR), '-ac', '2',
                    '-i', raw, '-c:a', 'pcm_s16le', wav], check=True)
    print(f'循环成品 {len(out)/SR:.3f}s -> {wav}')

    # 接缝连续性检查
    seam = lenA - F
    print(f'接缝位于 t={seam:.3f}s：')
    for d in [-0.3, -0.1, 0, 0.1, 0.3]:
        i0 = int((seam + d) * SR); i1 = i0 + int(0.2 * SR)
        print(f'  接缝{d:+.1f}s  {rdb(out[i0:i1]):7.2f} dBFS')


def cmd_eq(args):
    """EQ 让位 + 混响：削低频/中低频、压 3k 存在感区、补 9k 空气感，再叠 20% 混响。"""
    work = os.path.abspath(args.work)
    os.makedirs(work, exist_ok=True)
    loop = os.path.join(work, 'music_loop.wav')
    if not os.path.exists(loop) and os.path.exists(args.music):
        loop = args.music
    eqd = os.path.join(work, 'eqD.wav')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', loop, '-af',
                    'highpass=f=70,'
                    'equalizer=f=250:t=q:w=1.1:g=-3,'
                    'equalizer=f=900:t=q:w=1.0:g=-1.5,'
                    'equalizer=f=3000:t=q:w=1.3:g=-5.5,'
                    'equalizer=f=9000:t=q:w=1.0:g=2',
                    eqd], check=True)
    out = os.path.join(work, 'eqD_rev.wav')
    ir = args.ir
    if not ir:
        default_ir = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  '..', 'assets', 'reverb_ir.wav')
        if os.path.exists(default_ir):
            ir = default_ir
    if ir and os.path.exists(ir):
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', eqd, '-i', ir,
                        '-filter_complex',
                        '[0:a][1:a]afir=wet=0.2:gtype=none:irfmt=mono[wet];'
                        '[0:a][wet]amix=inputs=2:weights=1 1:normalize=0[o]',
                        '-map', '[o]', '-c:a', 'pcm_f32le', out], check=True)
    else:
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', eqd, '-c:a', 'pcm_f32le', out],
                       check=True)
    print('EQ  ->', eqd)
    print('EQ+混响 ->', out)
    m = decode(out)
    print(f'处理后音乐 RMS {rdb(m):.2f} dBFS')


def cmd_mix(args):
    work = os.path.abspath(args.work)
    os.makedirs(work, exist_ok=True)
    VOICE = decode(args.voice)
    MUSIC = decode(args.music)
    n = min(len(VOICE), len(MUSIC))
    VOICE, MUSIC = VOICE[:n], MUSIC[:n]
    print(f'voice {len(VOICE)/SR:.4f}s   music {len(MUSIC)/SR:.4f}s')

    # ---- 侧链闪避（与人声包络联动）----
    FR = 480  # 10ms
    m = len(VOICE) // FR
    r = np.sqrt((VOICE[:m * FR].reshape(m, FR, 2) ** 2).mean(axis=(1, 2)) + 1e-12)
    ed = 20 * np.log10(r)
    LO, HI = -46., -30.
    g = np.clip((ed - LO) / (HI - LO), 0, 1)

    def smooth(g, atk, rel):
        cur = 0.
        out = np.empty_like(g)
        a, rl = max(1, atk), max(1, rel)
        for i, x in enumerate(g):
            cur = cur + (x - cur) / a if x > cur else cur + (x - cur) / rl
            out[i] = cur
        return out

    gate = smooth(g, 3, 25)   # attack 30ms / release 250ms

    # ---- 音量档位 ----
    # 默认按「百分比」给档：percent 表示 BGM 的播放电平 = 参考电平的 percent%
    #   ref=voice  -> 参考电平 = 人声 RMS      （推荐：背景永远按人声比例走，换片不用重调）
    #   ref=source -> 参考电平 = 音乐素材 RMS   （字面口径：相对素材原声衰减）
    # 若显式给了 --base（绝对 dB），则忽略百分比。
    if args.base is not None:
        base_level = args.base
        how = f'绝对 BASE {base_level:.2f} dBFS'
    else:
        ref = rdb(VOICE) if args.ref == 'voice' else rdb(MUSIC)
        base_level = ref + 20 * np.log10(max(args.percent, 1e-6) / 100.0)
        how = (f'{args.percent:g}% × 参考电平({args.ref}={ref:.2f} dBFS) '
               f'= {base_level:.2f} dBFS')

    base_db = base_level - rdb(MUSIC)
    gain_db = base_db - args.duck * gate
    gain_s = np.repeat(gain_db, FR)[:n]
    if len(gain_s) < n:   # 尾部不足一帧时补齐
        gain_s = np.pad(gain_s, (0, n - len(gain_s)), constant_values=gain_s[-1])
    music_out = MUSIC * (10 ** (gain_s / 20))[:, None]

    mix = VOICE + music_out
    peak = np.abs(mix).max()
    if peak > 0.97:
        mix = mix * (0.97 / peak)
        print(f'限幅 {20*np.log10(peak):.2f} -> -0.26 dBFS')

    raw = os.path.join(work, 'mix_raw.f32')
    mix.astype(np.float32).tofile(raw)
    wav = os.path.join(work, 'mix_raw.wav')
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'f32le', '-ar', str(SR), '-ac', '2',
                    '-i', raw, '-c:a', 'pcm_s16le', wav], check=True)

    print(f'voice RMS {rdb(VOICE):.2f} dBFS | music_out RMS {rdb(music_out):.2f} dBFS')
    print(f'BGM 档位: {how}')
    print(f'  闪避前音乐电平 {base_level:.2f} dBFS（相对人声 {base_level - rdb(VOICE):+.1f} dB）')
    print(f'  闪避后音乐电平 {rdb(music_out):.2f} dBFS（相对人声 {rdb(music_out) - rdb(VOICE):+.1f} dB）')
    print(f'mix RMS {rdb(mix):.2f} dBFS  peak {20*np.log10(np.abs(mix).max()):.2f} dBFS')
    print(f'语音活动段：音乐/人声 在 1-4kHz 的能量比 = {band_ratio(music_out, VOICE):+.1f} dB '
          f'（负值 = 音乐低于人声）')
    print('->', raw)
    print('->', wav)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)

    a = sub.add_parser('loop')
    a.add_argument('--src', required=True)
    a.add_argument('--work', required=True)
    a.add_argument('--target', type=float, default=0.0,
                   help='目标时长秒数；0=跟随 --voice 长度（推荐）')
    a.add_argument('--voice', default='', help='人声成片路径，用于自动决定目标时长')
    a.add_argument('--fade', type=float, default=2.0)
    a.set_defaults(func=cmd_loop)

    b = sub.add_parser('mix')
    b.add_argument('--voice', required=True)
    b.add_argument('--music', required=True)
    b.add_argument('--work', required=True)
    b.add_argument('--percent', type=float, default=18.0,
                   help='BGM 音量百分比（默认 18）')
    b.add_argument('--ref', choices=['voice', 'source'], default='voice',
                   help='百分比参考基准：voice=人声电平(默认)，source=音乐素材电平')
    b.add_argument('--base', type=float, default=None,
                   help='绝对 BASE 电平(dBFS)，给了则忽略 --percent')
    b.add_argument('--duck', type=float, default=9.0)
    b.set_defaults(func=cmd_mix)

    c = sub.add_parser('eq')
    c.add_argument('--music', required=True)
    c.add_argument('--work', required=True)
    c.add_argument('--ir', default='', help='混响脉冲响应 wav，可选')
    c.set_defaults(func=cmd_eq)

    args = ap.parse_args()
    args.func(args)


if __name__ == '__main__':
    main()
