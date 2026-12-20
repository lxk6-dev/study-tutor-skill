# example-heatmap-79 — 示例：heatmap 79 行版切成 12 块

行号按《前端可视化工程师.docx》79 行版（无 `const radius = 10;`、无 greymap、无 #ifdef GL_ES）。
难度：★ 直接过 | ★★ 正常拆 | ★★★ 必须拆两半（先符号、再原理）。

| 块 | 行 | 主题 | 难度 | 过关标准（做到就算过） |
|---:|---|---|---|---|
| 1 | 1–2 | 组件签名 + 解构 props | ★ | 说出 export default 干嘛、size 默认 500 的规则、args 装什么 |
| 2 | 3–4 | useRef 盒子 + 全局 heat 开关 | ★ | 说出 .current 是什么、heat 从哪来、visible={heat} 干嘛 |
| 3 | 5–8 | useEffect + 离屏容器 | ★ | 说出为什么挪 -9999px 而不是 display:none、useEffect 何时跑 |
| 4 | 9–18 | heatmapJs.create + 渐变表 | ★ | 说出 gradient 的键和值是什么、create 各配置的作用 |
| 5 | 19–24 | 实例参数 blur/radius/maxOpacity/width/height | ★ | 说出 5 个参数各自作用 |
| 6 | 25–33 | 投影打点 points | ★★ | 说出 map 在干嘛、projection 把什么变什么、+size/2 为什么、Math.floor |
| 7 | 34–38 | setData → CanvasTexture → uniform → 依赖数组 | ★★ | 说出 canvas 怎么变纹理、texture 塞到哪、[] 什么意思 |
| 8 | 39–45 | JSX 外壳（group/mesh/planeGeometry/shaderMaterial） | ★★ | 说出 <> 标签、visible、ref、planeGeometry 4 个参数、transparent、DoubleSide |
| 9 | 46–57 | 顶点着色器 vertexShader | ★★★ | 说出 varying/uniform 区别、vUv 流转、gl_Position 那行的三个矩阵 |
| 10 | 58–67 | 片元着色器 fragmentShader | ★★★ | 说出 gl_FragColor 怎么算出来的 |
| 11 | 68–74 | uniforms 初值 | ★★ | 说出两层 value 为什么、greyMap 为什么一直 undefined |
| 12 | 75–79 | 闭合 | ★ | 说出 />、</mesh>、</group>、);、} 各自关的谁 |

## 拆分提示

- 块 9 拆两半：9a = 47–51（varying / uniform 声明 + main + vUv = uv）；9b = 52–55（height / transformed / gl_Position）。
- 块 10 拆两半：10a = 59–64（precision + 声明 + main）；10b = 65（gl_FragColor 那一行）。
- 块 4、5 属于「短常量行」，按约束 2 合成一屏直接过，不逐行考。
