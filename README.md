# 口播精剪 · Skill

把口播/讲课/自拍视频处理成可直接发布的竖版成片 + 3:4 封面。

适用于支持 Agent Skills 标准的 AI 工具（Claude Code、Cursor 等）。把本目录放进对应工具的 skills 目录，AI 读到 `SKILL.md` 即可按流程出片。

## 目录结构

```
koubo-jingjian-skill/
├── SKILL.md                       # 主指令（流程 + 脚本调用）
├── CHANGELOG.md                   # 流程变更记录
├── README.md
├── scripts/
│   ├── make_cover.py              # 封面：自动选帧 / 祛斑祛痣 / 原色无滤镜 / 排版
│   ├── bgm_mix.py                 # BGM：只用于 loop 铺满时长（EQ/侧链为旧链，仅明确要闪避时用）
│   ├── build.py                   # 混音落盘 / 嵌封面 / 交付
│   └── caption.js                 # 双语字幕样式模板
├── assets/
│   ├── Aa研宋.ttf                 # 封面字体（详见下方版权声明）
│   ├── reverb_ir.wav              # 混响脉冲响应
│   └── bgm/                       # 3 个常用 BGM + MANIFEST.md（raw 直链 / 电平 / 音量算法）
└── references/
    ├── 完整提示词.md              # 自包含可复用提示词（粘贴即用）
    └── 执行手册.md                # 详细技术参数（改档位/排错时才读）
```

## 安装依赖

```bash
pip install numpy Pillow
# ffmpeg / ffprobe 需可在 PATH 中直接调用
```

字体与混响 IR 随 skill 提供，脚本优先读取 `assets/` 下的文件；找不到时字体回退到系统安装的 Aa研宋 / 宋体。

## 用法

给 AI 发视频文件 + 封面标题（可带副标题），例如：

> 处理这段口播视频，封面标题「运气努力」

默认标准：开头留 0.6s、硬切无转场、双语字幕、视频美颜祛斑祛痘 100/磨皮 0、**不加 BGM**（指定素材则直接在 ChatCut 内加固定音量、不闪避、**不淡入淡出**）、**生成完成不立即导出**（等用户明确指令）、3:4 封面四角大字**原色无滤镜**、只交付带内嵌封面的成片 + 一张封面 JPEG。

**封面顺序（硬规则）**：先美颜 → **加字幕之前**导出无字幕中间片 → 从该片抽帧做封面 → 恢复字幕再导正式成片。禁止从带字幕的成片抽封面。封面默认 `--retouch 0`，完全跳过祛斑祛痣（源片已处理，二次叠加会做成鬼脸）；默认**不加滤镜**，底图原色直出（滤镜会压暗肤色、视觉上把斑痣显出来），仅用户明确要求时传 `--filter`。

需要改档位（BGM、字幕位置、字符替换、剪头尾、指定封面帧、画中画位置）直接说明，或看 `references/完整提示词.md` 末尾的「本次变更」。

## 脚本也可以单独调用

```bash
# 封面（源必须是美颜无字幕中间片）
python3 scripts/make_cover.py --src 美颜无字幕.mp4 --title 运气努力 \
    --work ./out --retouch 0 --crop 0,0,1080,1440

# BGM（仅指定素材时）：短曲先 loop 铺满，再在 ChatCut 内加音轨、固定音量、不闪避
python3 scripts/bgm_mix.py loop --src 音乐.mp3 --work ./out --voice 人声.mp4
# ChatCut: push_asset → edit_track(audioDucking:null) → edit_item(decibelAdjustment=目标RMS−素材RMS)
#          → export → ffmpeg volume+alimiter 整体归一到 −16.7 LUFS（不重混音）
# 旧链 bgm_mix.py eq/mix 仅当用户明确要闪避时才用

# 嵌封面 + 交付（只交付一张 JPEG）
python3 scripts/build.py cover   --video 成片.mp4 --cover ./out/封面.jpg --out 成片_带封面.mp4
python3 scripts/build.py deliver --video 成片_带封面.mp4 --title 运气努力 --cover ./out/封面.jpg
```

交付目录默认 `~/Desktop/国学自媒体/<标题>/`，可用环境变量 `KOUBO_DELIVER_ROOT` 覆盖。

## BGM 素材库

`assets/bgm/MANIFEST.md` 收录 3 个常用 BGM（`huanghun.mp3` / `xilou.mp3` / `yinde.mp3`）的时长、电平、推荐音量算法与 raw 直链，方便在别的 AI / 别的设备上直接拉取调用。

> **版权提醒**：这些是商用音乐文件，本仓库为公开仓库。公开分发或使用前请自行确认版权授权；建议把仓库设为 private 后再存放这类素材。

## 字体版权声明

`assets/Aa研宋.ttf` 内嵌版权信息：

```
Copyright(c) 2021 HanMeiHutong (XiaMen) Technology Co.Ltd., All rights reserved.
```

该字体为**权利保留的商业字体**。本仓库将其随 skill 分发，仅用于个人学习交流；**商业使用、再分发或以任何形式公开传播请自行联系版权方取得授权**。若你无权使用，可删除 `assets/Aa研宋.ttf`，脚本会自动回退到系统已安装的字体，或把自有授权字体放到该路径并改名为 `Aa研宋.ttf`。
