# BGM 素材库

三个常用 BGM，放在本目录。跨 AI / 跨设备调用时直接用下面的 raw 链接下载，避免中文路径编码问题。

| 文件 | 原始名称 | 时长 | RMS | 峰值 | raw 链接 |
|---|---|---:|---:|---:|---|
| `huanghun.mp3` | 黄昏 (尾奏版)（胡雨泽 Remix）一胡雨泽 | 27.61s | -14.68 dBFS | -0.83 dBFS | [下载](https://raw.githubusercontent.com/JeffGu88/koubo-jingjian-skill/main/assets/bgm/huanghun.mp3) |
| `xilou.mp3` | 西楼（DJ-张博） | 44.96s | -14.55 dBFS | -0.08 dBFS | [下载](https://raw.githubusercontent.com/JeffGu88/koubo-jingjian-skill/main/assets/bgm/xilou.mp3) |
| `yinde.mp3` | 阴德 | 54.91s | -13.10 dBFS | -0.97 dBFS | [下载](https://raw.githubusercontent.com/JeffGu88/koubo-jingjian-skill/main/assets/bgm/yinde.mp3) |

## 在 ChatCut 里使用（18% 口径，不闪避）

1. 素材短于成片：先 `python3 scripts/bgm_mix.py loop --src assets/bgm/<文件>.mp3 --work <work> --voice <人声成片.mp4>`，只循环铺满时长。
2. `push_asset` 导入 → `edit_track action=create type=audio audioDucking:null` → `edit_item` 铺满时间线。
3. 音量计算：**目标 BGM RMS = 人声 RMS − 14.9 dB**；`decibelAdjustment = 目标 RMS − 上表素材 RMS`。
   例如人声 RMS −36.11 dBFS 时：`huanghun.mp3` 用 −36.3 dB，`xilou.mp3` 用 −36.5 dB，`yinde.mp3` 用 −38.0 dB。
4. `export` 导出 → ffmpeg `volume+alimiter` 整体归一到 −16.7 LUFS（不重混音）。

> 注意：这些是商用音乐文件，仓库为公开仓库。若用于公开分发，请自行确认版权授权；建议把仓库设为 private 再存放。
