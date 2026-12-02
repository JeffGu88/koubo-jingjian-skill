# 流程变更记录

## 2026-12-02

对齐本次《运气努力》成片实操后定下的默认标准。

**封面（顺序改为硬规则）**

- 先完成精剪 + 全部片段美颜，**加字幕之前**隐藏字幕导出「美颜无字幕」中间片，从该片抽帧做封面；随后恢复字幕再导正式成片。禁止从带字幕的成片抽封面（会把双语字幕裁进封面）。
- `make_cover.py` 新增 `remove_spots_moles()`：频率分离祛斑之后，按局部肤色参考清掉脸颊/下巴的离散斑点与痣，保留高频毛孔纹理，不动眼鼻唇。
- 封面祛斑强度默认 **100 → 40**。美颜后的素材再用 100 档会二次过度处理，把皮肤和眼睛做成「鬼脸」，用户明确拒绝。选帧必须挑眼睛看镜头、表情自然的帧。
- 9:16 成片转 3:4 时用 `--crop 0,0,1080,1440`，避开默认顶偏移带来的字幕残留。

**交付**

- `build.py deliver` 只交付**一张**封面 JPEG；PNG 原图留工作目录。交付目录不得同时出现 PNG 和 JPG，也不得出现无封面裸成片。
- 保留 `KOUBO_DELIVER_ROOT` 环境变量覆盖交付根目录。

**字幕**

- `caption.js` 新增可配置 `REPLACEMENTS` 映射（默认空），支持把某个字渲染成 emoji 或别的字而不改 ASR 卡片原文；重点词染色游标按原文长度推进，避免错位。字体栈加 `'Apple Color Emoji'`。
- 示例配置：`const REPLACEMENTS = { "钱": "💰" };`（本次内容专属，默认不启用）。

**其它**

- 开头气口 0.3s → **0.6s**。
- BGM 默认不加；指定素材时音量固定为人声电平的 18%（侧链闪避 9dB）。
- `references/` 新增 `完整提示词.md`（自包含可复用提示词）；`执行手册.md` 同步全部档位与必查清单。
- `SKILL.md` / `README.md` 同步以上规则。

**未改动**：`scripts/bgm_mix.py`（远端已有 18% 默认 + `assets/reverb_ir.wav` 自动加载，优于本地硬编码版）、`assets/` 二进制文件。


## 2026-12-02 11:40 补充：封面零祛斑祛痣

- 封面默认 `--retouch 0`：源片（美颜无字幕中间片）已经祛斑祛痣，封面不再做任何二次处理，
  只保留电影感滤镜 + 四角字。撤销上一版 `--retouch 40` 默认；`>0` 仅用于未美颜源，100 永久禁止。
- 频率分离与 `remove_spots_moles()` 函数保留，但仅在显式 `--retouch >0` 时执行。
- 本次《运气努力》封面改用无字幕中间片 t=37s（眼睛看镜头、嘴闭合），零 retouch 生成，重新嵌入并替换交付。
- `SKILL.md` / `README.md` / `references/` 文档同步。

## 2026-12-02 12:09 补充：封面默认不加滤镜

- 封面底图**默认原色直出**，不再叠加电影感滤镜。源片已美颜，滤镜会压暗压黄肤色、
  视觉上把斑痣显出来，看起来像没美颜；用户明确要求永久取消。
- `scripts/make_cover.py`：参数反转为 `--filter`（仅当用户明确要电影感时才加，沿用旧参数），
  `--no-filter` 保留为隐藏兼容项；文档与提示词同步。
- 交付《运气努力》无滤镜封面，重新嵌入 attached_pic 并替换成片。

## 2026-12-02 12:25 补充：BGM 直接在 ChatCut 里做（不闪避）

- 用户听完 A/B 对比后定：**不需要闪避，BGM 直接在 ChatCut 里做**。覆盖 12-01 的 `bgm_mix.py` 三步闪避链默认。
- 新流程：短曲先用 `bgm_mix.py loop` 只循环铺满时长 → `push_asset` 导入 → `edit_track` 新建音轨且 `audioDucking:null` → `edit_item` 铺满时间线、固定 `decibelAdjustment`（目标 BGM RMS = 人声 RMS −14.9dB，18% 口径）、尾部 fadeOut 60 帧 → `export` → `ffmpeg volume+alimiter` 整体响度归一到 −16.7 LUFS。
- ⚠️ 不要用 `build.py mix` 归一 ChatCut 导出片，会丢掉刚在 ChatCut 做的音轨。
- 《运气努力》实测：音乐循环 RMS −14.91、人声 −36.11 → dB −36.3 → 导出 BGM 分量 −51.16 ✅，成品 −16.6 LUFS / TP −1.4。
- `bgm_mix.py` 的 `eq`/`mix` 脚本保留，仅当用户明确要闪避时使用。
- `SKILL.md` / `README.md` / `references/完整提示词.md` / `references/执行手册.md` 同步。

## 2026-12-02 12:30 补充：BGM 素材入库

- 新增 `assets/bgm/`：`huanghun.mp3`（27.61s / RMS −14.68）、`xilou.mp3`（44.96s / −14.55）、`yinde.mp3`（54.91s / −13.10）。
- 用英文文件名避免跨 AI 调用时中文路径编码问题；`assets/bgm/MANIFEST.md` 记录原始名称、时长/峰值/RMS、raw 下载直链与 18% 口径的 `decibelAdjustment` 算法。
- `SKILL.md` / `README.md` 加入素材库入口，README 附商用音乐版权提醒（仓库为 public）。
