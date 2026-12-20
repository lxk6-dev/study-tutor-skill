# glossary — 术语表（study-tutor）

首次出现：给原文 + 中文，登记本表编号；以后只引编号（例：「见 glossary #68」），不重复讲历史。

| # | 词 | 中文 | 一句话 |
|---:|---|---|---|
| 1 | export | 导出 | 把本文件定义的东西交给别的文件 import |
| 2 | default | 默认 | 本文件默认只交出这一个；import 时可改名 |
| 3 | import | 导入 | 从别的文件拿东西 |
| 4 | function | 函数 | 一段打包好、可重复调用的代码 |
| 5 | const | 常量 | 声明一个不能再改绑定的变量 |
| 6 | props (properties) | 属性 | React 传给组件的参数对象 |
| 7 | 类型注解 (type annotation) | — | `: HeatmapProps` 规定 props 的形状 |
| 8 | TypeScript (TS) | — | 微软 2012 的语言，给 JS 加类型检查 |
| 9 | 泛型 (generics) | — | 给类型"填参数"，如 `useRef<Mesh<…>>` |
| 10 | 解构赋值 (destructuring) | — | 按名字（对象）或按位置（数组）从里面取 |
| 11 | 默认值 (default value) | — | 解构里的 `=`，意思"没有就用" |
| 12 | 剩余属性 rest | — | `...args` 把没点名的收进新对象 |
| 13 | 展开 spread | — | `{...args}` 把对象摊平成属性 |
| 14 | 模板字符串 (template literal) | — | 反引号 `…` 的字符串，可多行 |
| 15 | 箭头函数 `() => {}` | — | 简写的函数写法 |
| 16 | `??` 空值合并 (nullish coalescing) | — | 左边是 null/undefined 就用右边 |
| 17 | `as` 类型断言 | — | 告诉 TS"把它当这个类型" |
| 18 | boolean | 布尔值 | true / false |
| 19 | undefined / null | 未定义 / 空 | 没有值 |
| 20 | 数组 `[ ]` / 对象 `{ }` | — | 数组按位置数；对象按名字 |
| 21 | `#RRGGBB` | 十六进制颜色 | R 红 G 绿 B 蓝，两位一组 0–255 |
| 22 | React | — | Facebook 2013 年开源的 UI 库；组件＝返回 UI 的函数 |
| 23 | 组件 (component) | — | 一个函数 `Heatmap(props)`，返回 JSX |
| 24 | JSX | — | JavaScript XML，把 `<标签>` 写进 JS 的语法糖 |
| 25 | 标签 / 自闭合 | tag / self-closing | `<group>…</group>` 成对；`<mesh />` 自闭合 |
| 26 | useRef | — | React Hook：返回 `{ current }` 盒子，跨渲染保存 |
| 27 | `.current` | 当前 | useRef 盒子里装东西的字段 |
| 28 | useConfigStore | — | 项目自定义全局状态 Hook（来自 Zustand） |
| 29 | Zustand | — | pmndrs 的 React 状态管理库 |
| 30 | useState（对比） | — | React 自带状态，只在本组件内 |
| 31 | useEffect | — | React Hook：渲染后执行副作用 |
| 32 | 副作用 (side effect) | — | 渲染之外的动作（建实例、造纹理…） |
| 33 | 依赖数组 (dependency array) | — | `[]` 空数组＝只跑一次 |
| 34 | Hook（钩子） | — | React 16.8（2019）的函数组件能力 |
| 35 | `!` 非空断言 | — | 对 TS 说"我保证以后会填上，别报错" |
| 36 | React Three Fiber (R3F) | — | 2019 pmndrs，把 three.js 包成 React 组件 |
| 37 | DOM | 文档对象模型 | 浏览器把 HTML 变成 JS 对象（W3C 1998） |
| 38 | document | 文档 | 浏览器给的整份文档对象 |
| 39 | createElement | 创建元素 | `document.createElement("div")` |
| 40 | appendChild | 追加子节点 | 把元素挂进 body |
| 41 | style / position: absolute | 样式 / 绝对定位 | 行内样式；挪到屏幕外 `-9999px` |
| 42 | canvas | 画布 | 浏览器里能画的位图区域 |
| 43 | heatmap.js | — | 2014 年前后 Patrick Wied 的开源热力图库 |
| 44 | create | 创建 | `heatmapJs.create({...})` 造实例 |
| 45 | container | 容器 | 画在哪个 DOM 元素里 |
| 46 | gradient | 渐变 | 0–1 归一化值 → 颜色 的映射表 |
| 47 | blur（高斯模糊） | 模糊 | 让热力点边缘平滑 |
| 48 | radius | 半径 | 每个点影响的像素范围 |
| 49 | maxOpacity | 最大不透明度 | max 最大 + opacity 不透明度 |
| 50 | GeoJSON | — | 2008 的地理数据 JSON 格式 |
| 51 | features | 要素 | GeoJSON 里的要素数组 |
| 52 | map | 映射 | 数组方法：遍历并返回等长新数组 |
| 53 | projection | 投影 | 经纬度 → 平面 x/y 的函数（d3-geo） |
| 54 | 墨卡托投影 (Mercator) | — | 把地球摊平的地图投影法 |
| 55 | coordinates | 坐标（复数） | `[经度, 纬度]` |
| 56 | geometry | 几何 | `geometry.coordinates` |
| 57 | properties | 属性 | `properties.value` 病害严重度 |
| 58 | Math.floor | 向下取整 | 小数 → 小的整数 |
| 59 | three.js | — | 2010 年的 WebGL 3D 库 |
| 60 | Mesh | 网格 | 几何体（形状）+ 材质（怎么画） |
| 61 | PlaneGeometry | 平面几何体 | 参数：宽、高、宽分段、高分段 |
| 62 | ShaderMaterial | 着色器材质 | 用自己写的 GLSL 决定怎么画 |
| 63 | CanvasTexture | 画布纹理 | 把 canvas 内容变成 three.js 纹理 |
| 64 | texture | 纹理 | 贴到物体上的图 |
| 65 | needsUpdate | 需要更新 | 脏标记：下一帧重传 GPU |
| 66 | material | 材质 | 物体怎么被画（颜色/贴图…） |
| 67 | uniforms | — | uniform 的复数：着色器里的"全局常量" |
| 68 | uniform | 统一变量 | 所有顶点/像素都一样的变量（如 u_color） |
| 69 | value（uniform 的） | 值 | three.js 约定 `{ 名称: { value: 值 } }` |
| 70 | GLSL | — | OpenGL 着色语言（2004 前后）；WebGL 2011 |
| 71 | 顶点着色器 vertex shader | — | 每个顶点跑一次 |
| 72 | 片元着色器 fragment shader | — | 每个片元（≈像素）跑一次 |
| 73 | varying | 变化的 | 顶点算、插值传给片元的变量（vUv） |
| 74 | vec2 / vec3 / vec4 | 向量 | 2/3/4 个 float 的组合 |
| 75 | float | 浮点数 | 带小数的数 |
| 76 | sampler2D | 二维纹理采样器 | 用来读一张 2D 纹理 |
| 77 | texture2D | 二维采样 | `texture2D(greyMap, uv)` 取 RGBA |
| 78 | void / main | 空 / 主入口 | 无返回值；每个顶点/片元执行一次 |
| 79 | uv | 纹理坐标 | 0–1 的横纵坐标 |
| 80 | frgColor | 片元颜色 | fragment color 的缩写 |
| 81 | alpha (a) | 透明通道 | RGBA 里的 A |
| 82 | gl_Position | — | GL 内置输出：顶点最终位置 |
| 83 | projectionMatrix | 投影矩阵 | 把视图空间变到裁剪空间 |
| 84 | modelViewMatrix | 模型视图矩阵 | 模型矩阵 × 视图矩阵 |
| 85 | 齐次坐标 | homogeneous | `vec4(x, y, z, 1.0)` 补第 4 维让矩阵能平移 |
| 86 | precision / highp | 精度 / 高精度 | 声明 float 精度（high precision） |
| 87 | gl_FragColor | — | 片元最终颜色 |
| 88 | DoubleSide | 双面 | side 面；正反都画 |
| 89 | transparent | 透明 | 开透明混合，alpha 才生效 |
