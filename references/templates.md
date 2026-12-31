# templates — 输出模板与范例（精讲 + 网页动画版）

> 代码/网页动画是**画笔**：用 HTML/CSS/JS 把知识画出来，不主动逐行讲解动画源码；只有用户明确问实现时才讲。
>
> 必要难度提醒：不要用“看着顺、听着懂”代替掌握；小测/复测先闭卷回忆，想不起来再补看，然后再测；答得太轻松就加难度，完全答不出就先补前置。

## 1. 每块讲解（固定顺序）

```
【第 N 块｜位置/主题｜★难度】
回顾：上一块说了……（1 句，≤20 字）
已有知识连接：这块接在你已经会的……上（1 句）
本块过关标准：……

材料 / 原文：
……

精讲：
1. 一句话定义：……
2. 来源 / 历史：……
3. 当初解决什么问题：……
4. 为什么这样设计：……
5. 具体事例（用具体事例理解抽象概念）：……
6. 细化（用自己的话 + 联系已知知识或经历）：……
7. 常见误区：……
8. 边界：什么时候不适用：……

网页动画 / 代码演示：
（完整可运行 HTML/CSS/JS；必须有 播放·暂停 / 单步 / 重播）
（说明：点哪个按钮看什么变化）

一句话：……
后面哪用到 / 和谁连：……

动手题：……

小测（答完发我；5–6 题；含 1 道必答费曼反向；至少 1 道不能靠原句挖空答出）：
1. ……（回忆）
2. ……（辨析 / 反事实）
3. ……（动手 / 改错）
4. ……（应用 / 换情境）
5. 费曼反向：用你自己的话把这块讲给“萌新”听，不能跳过。
6. ……（可选：跨块 / 综合）
```

## 2. 批改

```
第 1 题 ✅/⚠️/❌ 你的答案：…… → 对 / 错在哪：……
第 2 题 …
```

- 全对且费曼反向答清 → 「第 N 块过关」→ progress.md 标 ✅ → 进下一块（或先抽查）。
- 费曼反向没答 / 讲不清 → 不能过关；只补讲缺口，换角度再答一次。
- 有错 → **只重讲错的那一点** → 换个例子 → 再出 1 题 → 等回答。
- 追加 wrongbook.md：`| 日期 | 块/行 | 题点 | 你的答案 | 错因 | 未复测 |`

## 3. 抽查（每 3 块 1 次）

```
【抽查｜第 M 块】……？   （1 题，一句话答就行）
```

答错 → 该块改回「已讲未测」，只重讲错点。

> 抽查和「考试日程」里的到期复测一起做，不额外加量；先做到期复测，再做抽查。

## 4. 动手题范例

- 在网页动画里点“单步”走到第 3 步 → 哪个节点先变？
- 把动画速度从 1 改成 0.25 → 你能看清哪一步？
- 把条件里的 `>` 改成 `>=` → 边界结果变不变？
- 把示例里的数字从 10 改成 20 → 结果会怎样？

## 5. 费曼反向范例

> 用你自己的话，把这行讲给一个从没学过这个领域的“萌新”听；讲完我挑错，不替你讲。

每次小测、复测、阶段卷都必须有 1 道费曼反向题，未答不能过关。

## 6. 一句话 / 逐词表范例

一句话：`string name = "小明";` → 声明一个叫 `name` 的文本变量，里面装着“小明”。

| 词/符号 | 意思 |
|---|---|
| `string` | 字符串类型：这个变量装文字 |
| `name` | 变量名：以后用这个名字代指它 |
| `=` | 赋值：把右边的内容放进左边 |
| `"小明"` | 字符串字面量：英文双引号包住的文字 |
| `;` | 语句结束符：这一行到此结束 |

## 7. 知识块模板（非代码：概念 / 公式 / 单词 / 操作步骤）

```
【第 N 块｜主题：xxx｜★难度】
回顾：上一块说了……（1 句）
已有知识连接：这块接在你已经会的……上（1 句）
本块过关标准：能用自己的话说出 xxx 是干什么的，并判断一个例子。

一句话定义：……

来源 / 历史：……

当初解决什么问题：……

为什么这样设计：……

具体事例（用具体事例理解抽象概念）：……

细化（用自己的话 + 联系已知知识或经历）：……

常见误区：……

边界：什么时候不适用：……

网页动画 / 交互演示：
（完整可运行 HTML/CSS/JS，带 播放·暂停 / 单步 / 重播）

动手题：改动画参数 / 举反例 / 用它解释一个现象

小测（答完发我；5–6 题；含 1 道必答费曼反向）：
1. ……（回忆）
2. ……（辨析 / 反事实）
3. ……（动手 / 改错）
4. ……（应用 / 换情境）
5. 费曼反向：用你自己的话把这块讲给“萌新”听，不能跳过。
6. ……（可选：跨块 / 综合）
```

## 8. 考试式复测 / 阶段卷模板（testing effect）

### 8.1 单块复测（D+1 / D+3 / D+7 / D+14 / D+30）

```
【复测｜第 N 块｜D+X｜5–8 分钟】
先闭卷回答，不要翻资料；答完我再批改。
1. ……（回忆 / 应用）
2. ……（换情境 / 反事实）
3. 费曼反向：用自己的话把这块讲给“萌新”听（必答，不能跳过）。
```

批改后：

- 答对 → 记录“复测通过”，按日程进入下一次间隔。
- 答错 → 只重讲错点 → 换例子 → 再出 1 题；该块改回 `📖 已讲未测`，在 D+1 加一次复测。
- 费曼反向没答或讲不清 → 不能算复测通过。
- 答得太轻松 → 下一题加难度（换情境 / 反事实 / 跨块）；完全答不出 → 先补前置或给最小提示再测。

### 8.2 阶段卷（阶段结尾或每 5 块；20–24 题，40–50 分钟）

```
【阶段卷｜第 X–Y 块｜20–24 题｜40–50 分钟｜闭卷】
一次发完整套题，全部答完再发我批改；不要翻资料。
难度：★ 基础 ≤30% ｜ ★★ 理解/应用 ≥50% ｜ ★★★ 综合 ≥15%
至少含 1 道改错题 + 1 道跨块综合题；简答/改错/动手/费曼题不少于一半。
D 组必须含 1 道费曼反向题，必答，不能跳过。

A 基础提取（5–6 题，换表述，不照抄原文）
1. …… ★
2. ……
B 理解辨析（6–7 题：为什么 / 异同 / 反例 / 误区 / 选择并说明理由）
1. ……
C 应用变式（5–6 题：改错 / 计算 / 换情境 / 预测结果）
1. ……
D 综合迁移（4–5 题：跨块混合 / 找错中错 / 讲给萌新 / 设计例子）
1. ……（含 1 道费曼反向，必答）
```

批改后：逐题 ✅/⚠️/❌ → 只重讲错点 → 错题写进 `wrongbook.md` 和 `knowledge-map.md` → 隔 1 天出 4–6 题同概念变式重测卷（含 1 道费曼反向必答）。费曼题未作答或讲不清 → 本次阶段卷不算完成。

### 8.3 记录格式（写入 progress.md 的「考试日程」）

```
| 日期 | 类型 | 范围 | 题量 / 时长 | 状态 |
|---|---|---|---|---|
| YYYY-MM-DD | D+1 复测 | 第 N 块 | 2–3 题 / 5–8 分钟（含费曼必答） | ⬜ 待考 |
| YYYY-MM-DD | 阶段卷 | 第 X–Y 块 | 20–24 题 / 40–50 分钟（D 组含费曼必答） | ⬜ 待考 |
| YYYY-MM-DD | 同概念变式重测 | 第 X–Y 块错题 | 4–6 题 / 10–15 分钟（含费曼必答） | ⬜ 待生成 |
```

### 8.4 诊断题（开课前前置检查）

```
【诊断｜第 N 块前置｜2–3 题｜3–5 分钟】
闭卷答，答完我再批改；答错先补前置，再讲新块。
1. ……（查旧概念）
2. ……（查易错点，优先从 question-bank 抽）
```

- 题目从 `state/question-bank.md` 按概念ID抽取；没有就新建并先入库。
- 诊断通过 → 在 `knowledge-map.md` 标对应概念 ✅；答错 → 标 ⚠️ 并写进 `wrongbook.md`。

## 9. 网页动画最小模板

要求：单文件、无外部依赖、可暂停/单步/重播、画布自适应。

```html
<!doctype html>
<html lang='zh-CN'>
<head>
  <meta charset='utf-8'>
  <meta name='viewport' content='width=device-width, initial-scale=1'>
  <title>第 N 块 · 网页动画演示</title>
  <style>
    body { margin: 0; background: #0f1218; color: #e8eef7; font-family: system-ui, sans-serif; }
    .wrap { max-width: 920px; margin: 0 auto; padding: 20px; }
    canvas { width: 100%; height: auto; background: #151a23; border-radius: 12px; display: block; }
    .bar { display: flex; gap: 10px; margin-top: 12px; flex-wrap: wrap; }
    button { padding: 8px 14px; border-radius: 8px; border: 1px solid #3a4658; background: #1d2531; color: #e8eef7; cursor: pointer; }
    .hint { color: #9fb0c6; font-size: 14px; margin-top: 8px; }
  </style>
</head>
<body>
  <div class='wrap'>
    <canvas id='stage' width='900' height='480'></canvas>
    <div class='bar'>
      <button id='toggle'>暂停</button>
      <button id='step'>单步</button>
      <button id='replay'>重播</button>
    </div>
    <p class='hint' id='hint'>点“暂停/单步/重播”观察变化。</p>
  </div>
  <script>
    const canvas = document.querySelector('#stage');
    const ctx = canvas.getContext('2d');
    const hint = document.querySelector('#hint');
    let t = 0;
    let playing = true;
    let last = performance.now();

    function draw() {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      const x = 80 + t * 700;
      ctx.fillStyle = '#4da3ff';
      ctx.beginPath();
      ctx.arc(x, 240, 36, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#e8eef7';
      ctx.font = '18px system-ui';
      ctx.fillText('把这里的文字换成当前块的关键概念', 80, 60);
      hint.textContent = '进度：' + Math.round(t * 100) + '%';
    }

    function tick(now) {
      const dt = Math.min((now - last) / 1000, 0.05);
      last = now;
      if (playing) {
        t += dt * 0.4;
        if (t > 1) t = 0;
      }
      draw();
      requestAnimationFrame(tick);
    }

    document.querySelector('#toggle').onclick = (e) => {
      playing = !playing;
      e.target.textContent = playing ? '暂停' : '播放';
    };
    document.querySelector('#step').onclick = () => {
      playing = false;
      document.querySelector('#toggle').textContent = '播放';
      t = Math.min(1, t + 0.1);
      draw();
    };
    document.querySelector('#replay').onclick = () => {
      t = 0;
      playing = true;
      document.querySelector('#toggle').textContent = '暂停';
      draw();
    };

    draw();
    requestAnimationFrame(tick);
  </script>
</body>
</html>
```
