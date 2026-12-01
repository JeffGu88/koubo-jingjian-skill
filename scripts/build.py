# -*- coding: utf-8 -*-
"""
成片封装器（通用版 · 混音落盘 + 嵌封面 + 交付）
=================================================
用法:
    # 1) 混音落盘（人声 + mix_raw.f32 -> 成片），并自动归一到 -16.7 LUFS
    python3 build.py mix --voice <人声成片.mp4> --mix <工作目录>/mix_raw.f32 \
                   --work <工作目录> --out <成片名>.mp4

    # 2) 嵌封面（attached_pic，视频/音频 -c copy 不重编码）
    python3 build.py cover --video <成片>.mp4 --cover <封面>.jpg --out <成片>_带封面.mp4

    # 3) 交付（复制到 ~/Desktop/国学自媒体/<标题>/，旧版进 _旧版备份/）
    python3 build.py deliver --video <成片>_带封面.mp4 --title 努力温饱

固化参数（已验证：-16.7 LUFS / LRA 5.0 / TP -1.5 dBFS，与《努力温饱》一致）:
    - 落盘链: volume=13.5dB, alimiter=limit=0.8413:attack=5:release=50:level=disabled:asc=disabled
    - 禁用 loudnorm 动态模式（会把 LRA 从 6.0 压到 0.3，口播变平）
"""
import argparse, os, shutil, subprocess, sys, time

DELIVER_ROOT = os.environ.get(
    'KOUBO_DELIVER_ROOT', os.path.expanduser('~/Desktop/国学自媒体'))
AUDIO_CHAIN = ('volume=13.5dB,'
               'alimiter=limit=0.8413:attack=5:release=50:level=disabled:asc=disabled')


def sh(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-2000:], file=sys.stderr)
        raise SystemExit(f'命令失败: {" ".join(cmd[:6])}...')
    return r


def measure(path):
    """返回 (I, LRA, TP)。ebur128 输出含进度行，正则需先定位段落。"""
    s = subprocess.run(['ffmpeg', '-nostats', '-i', path, '-af', 'ebur128=peak=true',
                        '-f', 'null', '-'], capture_output=True, text=True).stderr
    import re
    def grab(pat, anchor):
        i = s.find(anchor)
        seg = s[i:] if i >= 0 else s
        m = re.search(pat, seg)
        return float(m.group(1)) if m else float('nan')
    return (grab(r'I:\s+(-?[\d.]+) LUFS', 'Integrated loudness:'),
            grab(r'LRA:\s+(-?[\d.]+) LU', 'Loudness range:'),
            grab(r'Peak:\s+(-?[\d.]+) dBFS', 'True peak:'))


def cmd_mix(args):
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or '.', exist_ok=True)
    cmd = ['ffmpeg', '-y', '-v', 'error', '-i', args.voice,
           '-f', 'f32le', '-ar', '48000', '-ac', '2', '-i', args.mix,
           '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '256k',
           '-af', AUDIO_CHAIN, args.out]
    sh(cmd)
    I, L, P = measure(args.out)
    print(f'落盘完成: {args.out}')
    print(f'  响度 I={I:.1f} LUFS  LRA={L:.1f}  TP={P:.1f} dBFS   (目标 -16.7 / 5.0 / -1.5)')


def cmd_cover(args):
    cmd = ['ffmpeg', '-y', '-v', 'error', '-i', args.video, '-i', args.cover,
           '-map', '0:v:0', '-map', '0:a:0', '-map', '1:v:0',
           '-c:v:0', 'copy', '-c:a', 'copy', '-c:v:1', 'mjpeg',
           '-disposition:v:1', 'attached_pic', args.out]
    sh(cmd)
    # 校验封面流：attached_pic 需单独查 stream_disposition
    fmt = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:1',
                          '-show_entries', 'stream=codec_name,width,height',
                          '-of', 'default=noprint_wrappers=1', args.out],
                         capture_output=True, text=True).stdout.split()
    disp = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:1',
                           '-show_entries', 'stream_disposition=attached_pic',
                           '-of', 'default=noprint_wrappers=1:nokey=1', args.out],
                          capture_output=True, text=True).stdout.strip()
    ok = (disp == '1')
    print(f'嵌封面完成: {args.out}')
    print(f'  封面流: {" ".join(fmt)}  attached_pic={disp}  {"✅" if ok else "❌"}')
    if not ok:
        raise SystemExit('attached_pic 未生效，请检查')


def cmd_deliver(args):
    d = os.path.join(DELIVER_ROOT, args.title)
    os.makedirs(d, exist_ok=True)
    bak = os.path.join(d, '_旧版备份')
    # 同名旧文件先入备份
    base = os.path.basename(args.video)
    tgt = os.path.join(d, base)
    if os.path.exists(tgt):
        os.makedirs(bak, exist_ok=True)
        shutil.move(tgt, os.path.join(bak, f'{base}.{time.strftime("%Y%m%d-%H%M%S")}.bak'))
    shutil.copy2(args.video, tgt)

    # 3:4 封面图一并交付（PNG 原图 + JPEG）
    covers = []
    if args.cover and os.path.exists(args.cover):
        covers.append(args.cover)
    src_dir = os.path.dirname(os.path.abspath(args.video))
    import glob
    for pat in (f'封面_{args.title}.jpg', f'封面_{args.title}.png',
                f'封面_{args.title}_*.png', f'封面_{args.title}_*.jpg'):
        for p in sorted(glob.glob(os.path.join(src_dir, pat))):
            if p not in covers:
                covers.append(p)
    # 封面若与视频不在同一目录，按标题在整棵工作目录里找 PNG 原图
    if not any(p.lower().endswith('.png') for p in covers):
        base = os.path.basename(args.cover) if args.cover else ''
        stem = os.path.splitext(base)[0] if base else f'封面_{args.title}'
        for p in sorted(glob.glob(os.path.join(src_dir, '**', f'{stem}*.png'),
                                  recursive=True)):
            if p not in covers:
                covers.append(p)
                break
    for c in covers:
        dst = os.path.join(d, os.path.basename(c))
        if os.path.exists(dst):
            os.makedirs(bak, exist_ok=True)
            shutil.move(dst, os.path.join(bak, f'{os.path.basename(c)}.{time.strftime("%Y%m%d-%H%M%S")}.bak'))
        shutil.copy2(c, dst)

    print(f'交付完成: {tgt}')
    print(f'  目录: {d}')
    for f in sorted(os.listdir(d)):
        if not f.startswith('.'):
            print('   -', f)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)

    m = sub.add_parser('mix')
    m.add_argument('--voice', required=True)
    m.add_argument('--mix', required=True)
    m.add_argument('--work', required=True)
    m.add_argument('--out', required=True)
    m.set_defaults(func=cmd_mix)

    c = sub.add_parser('cover')
    c.add_argument('--video', required=True)
    c.add_argument('--cover', required=True)
    c.add_argument('--out', required=True)
    c.set_defaults(func=cmd_cover)

    d = sub.add_parser('deliver')
    d.add_argument('--video', required=True)
    d.add_argument('--title', required=True)
    d.add_argument('--cover', default='', help='封面图路径，可选')
    d.set_defaults(func=cmd_deliver)

    args = ap.parse_args()
    args.func(args)


if __name__ == '__main__':
    main()
