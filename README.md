# 口播精剪 · Skill

把口播/讲课/自拍视频处理成可直接发布的竖版成片 + 3:4 封面。

适用于支持 Agent Skills 标准的 AI 工具（Claude Code、Cursor 等）。把本目录放进对应工具的 skills 目录，AI 读到 `SKILL.md` 即可按流程出片。

## 目录结构

```
koubo-jingjian-skill/
├── SKILL.md              # 主指令（流程 + 脚本调用）
├── README.md
├── scripts/
│   ├── make_cover.py     # 封面：自动选帧 / 祛斑 / 滤镜 / 排版
│   ├── bgm_mix.py        # BGM：循环 / EQ / 侧链混音
│   ├── build.py          # 混音落盘 / 嵌封面 / 交付
│   └── caption.js        # 双语字幕样式模板
├── assets/
│   ├── Aa研宋.ttf        # 封面字体（详见下方版权声明）
│   └── reverb_ir.wav     # 混响脉冲响应
└── references/
    └── 执行手册.md        # 详细技术参数（改档位/排错时才读）
```

## 安装依赖

```bash
pip install numpy Pillow
# ffmpeg / ffprobe 需可在 PATH 中直接调用
```

字体与混响 IR 随 skill 提供，脚本优先读取 `assets/` 下的文件；找不到时字体回退到系统安装的 Aa研宋 / 宋体。

## 用法

给 AI 发视频文件 + 封面标题（可带副标题），例如：

> 处理这段口播视频，封面标题「努力温饱」，副标题「看完你会重新认识努力」

默认标准：精剪硬切、双语字幕、祛斑 100、不加 BGM、3:4 封面、只交付带内嵌封面的成片。需要改档位（BGM、字幕位置、剪头尾、指定封面帧）直接说明。

## 脚本也可以单独调用

```bash
# 封面
python3 scripts/make_cover.py --src 视频.mp4 --title 努力温饱 --work ./out --retouch 100

# BGM 三步（仅指定素材时）
python3 scripts/bgm_mix.py loop  --src 音乐.mp3 --work ./out --voice 人声.mp4
python3 scripts/bgm_mix.py eq    --music ./out/music_loop.wav --work ./out
python3 scripts/bgm_mix.py mix   --voice 人声.mp4 --music ./out/eqD_rev.wav --work ./out --out 成片.mp4

# 嵌封面 + 交付
python3 scripts/build.py cover   --video 成片.mp4 --cover ./out/封面.jpg --out 成片_带封面.mp4
python3 scripts/build.py deliver --video 成片_带封面.mp4 --title 努力温饱 --cover ./out/封面.png
```

交付目录默认 `~/Desktop/国学自媒体/<标题>/`，可用环境变量 `KOUBO_DELIVER_ROOT` 覆盖。

## 字体版权声明

`assets/Aa研宋.ttf` 内嵌版权信息：

```
Copyright(c) 2021 HanMeiHutong (XiaMen) Technology Co.Ltd., All rights reserved.
```

该字体为**权利保留的商业字体**。本仓库将其随 skill 分发，仅用于个人学习交流；**商业使用、再分发或以任何形式公开传播请自行联系版权方取得授权**。若你无权使用，可删除 `assets/Aa研宋.ttf`，脚本会自动回退到系统已安装的字体，或把自有授权字体放到该路径并改名为 `Aa研宋.ttf`。
