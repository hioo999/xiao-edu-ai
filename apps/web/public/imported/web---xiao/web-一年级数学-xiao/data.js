// 人教版小学一年级上册数学 · 教材数据
// 单元划分依据人教版一年级上册常见编排；教师可按本校实际教材在 data.js 中增删单元与题目。
// 题目结构统一：{ type, ...参数, options:[], answer:正确项下标 }
// type 取值：count(数图形) / compare(比多少) / shape(认图形) / calc(口算) / clock(认钟表) / position(位置)

const UNITS = [
  {
    id: 1,
    name: '准备课',
    sub: '数一数 · 比多少',
    color: '#FF9F43',
    lessons: [
      { title: '数一数', text: '数物体时一个一个地数，手口一致，数到几就是几。', demo: { type: 'count', shape: 'circle', count: 5 } },
      { title: '比多少', text: '把两种物体一一对应：有多余的那一种就“多”，没有多余的就是“同样多”。', demo: { type: 'compare', a: 3, b: 5 } }
    ],
    game: {
      type: 'count',
      title: '数一数小游戏',
      questions: [
        { type: 'count', shape: 'star', count: 6, options: ['5', '6', '7'], answer: 1 },
        { type: 'count', shape: 'apple', count: 4, options: ['3', '4', '5'], answer: 1 },
        { type: 'count', shape: 'circle', count: 8, options: ['7', '8', '9'], answer: 1 }
      ]
    },
    quiz: [
      { type: 'count', shape: 'heart', count: 3, q: '图里有几个？', options: ['2', '3', '4'], answer: 1 },
      { type: 'compare', a: 4, b: 4, q: '比一比哪边多', options: ['左边多', '右边多', '一样多'], answer: 2 },
      { type: 'count', shape: 'star', count: 7, q: '数一数', options: ['6', '7', '8'], answer: 1 }
    ]
  },
  {
    id: 2,
    name: '位置',
    sub: '上 · 下 · 前 · 后 · 左 · 右',
    color: '#FFC93C',
    lessons: [
      { title: '上和下', text: '位置是相对的。在上面的物体位置高，在下面的物体位置低。', demo: { type: 'position', dir: '上', items: ['桌子', '鞋子'] } },
      { title: '左和右', text: '写字的手是右手，另一侧是左手。以自己为中心分辨左右。', demo: { type: 'position', dir: '右', items: ['苹果', '香蕉'] } }
    ],
    game: {
      type: 'position',
      title: '找位置小游戏',
      questions: [
        { type: 'position', dir: '左', q: '苹果的哪一边是香蕉？', items: ['苹果', '香蕉'], options: ['上', '下', '左', '右'], answer: 2 },
        { type: 'position', dir: '上', q: '书的哪一边是铅笔？', items: ['书', '铅笔'], options: ['上', '下', '左', '右'], answer: 0 },
        { type: 'position', dir: '右', q: '小猫的哪一边是小狗？', items: ['小猫', '小狗'], options: ['上', '下', '左', '右'], answer: 3 }
      ]
    },
    quiz: [
      { type: 'position', dir: '下', q: '桌子的哪一边是鞋子？', items: ['桌子', '鞋子'], options: ['上', '下', '左', '右'], answer: 1 },
      { type: 'position', dir: '前', q: '小狗的哪一边是小猫？', items: ['小狗', '小猫'], options: ['前', '后', '左', '右'], answer: 0 },
      { type: 'position', dir: '左', q: '铅笔的哪一边是书？', items: ['铅笔', '书'], options: ['左', '右', '上', '下'], answer: 0 }
    ]
  },
  {
    id: 3,
    name: '1～5 的认识和加减法',
    sub: '认数 · 加法 · 减法',
    color: '#FF6B9D',
    lessons: [
      { title: '认识 1～5', text: '1、2、3、4、5 表示物体的个数，按顺序数越来越大。', demo: { type: 'count', shape: 'circle', count: 4 } },
      { title: '加号和减号', text: '把两部分合起来用“+”，从总数里去掉一部分用“-”。', demo: { type: 'calc', a: 2, b: 2, op: '+' } }
    ],
    game: {
      type: 'calc',
      title: '口算小游戏',
      questions: [
        { type: 'calc', a: 2, b: 3, op: '+', options: ['4', '5', '6'], answer: 1 },
        { type: 'calc', a: 5, b: 1, op: '-', options: ['3', '4', '6'], answer: 1 },
        { type: 'calc', a: 3, b: 2, op: '+', options: ['4', '5', '6'], answer: 1 }
      ]
    },
    quiz: [
      { type: 'calc', a: 1, b: 4, op: '+', q: '算一算', options: ['4', '5', '6'], answer: 1 },
      { type: 'count', shape: 'apple', count: 5, q: '数一数', options: ['4', '5', '6'], answer: 1 },
      { type: 'calc', a: 4, b: 2, op: '-', q: '算一算', options: ['1', '2', '3'], answer: 1 }
    ]
  },
  {
    id: 4,
    name: '认识图形（一）',
    sub: '长方体 · 正方体 · 圆柱 · 球',
    color: '#5FC97A',
    lessons: [
      { title: '立体图形', text: '长方体和正方体方方正正，圆柱能滚动也能立着，球到处都能滚。', demo: { type: 'shape', shapes: ['长方体', '正方体', '圆柱', '球'] } },
      { title: '区分特征', text: '正方体六面一样大；长方体对面一样大；圆柱两头是圆。', demo: { type: 'shape', shapes: ['正方体', '长方体'] } }
    ],
    game: {
      type: 'shape',
      title: '认图形小游戏',
      questions: [
        { type: 'shape', shapeKey: 'cube', options: ['正方体', '长方体', '圆柱', '球'], answer: 0 },
        { type: 'shape', shapeKey: 'cylinder', options: ['正方体', '长方体', '圆柱', '球'], answer: 2 },
        { type: 'shape', shapeKey: 'sphere', options: ['正方体', '长方体', '圆柱', '球'], answer: 3 }
      ]
    },
    quiz: [
      { type: 'shape', shapeKey: 'cuboid', q: '这个是什么？', options: ['正方体', '长方体', '圆柱', '球'], answer: 1 },
      { type: 'shape', shapeKey: 'sphere', q: '这个是什么？', options: ['正方体', '长方体', '圆柱', '球'], answer: 3 },
      { type: 'shape', shapeKey: 'cube', q: '这个是什么？', options: ['正方体', '长方体', '圆柱', '球'], answer: 0 }
    ]
  },
  {
    id: 5,
    name: '6～10 的认识和加减法',
    sub: '认数 · 连加连减',
    color: '#FF6B6B',
    lessons: [
      { title: '认识 6～10', text: '6、7、8、9、10 比 5 大，数物体时用它们表示更多个。', demo: { type: 'count', shape: 'star', count: 9 } },
      { title: '加减法', text: '6～10 之间也能加法和减法，方法和 1～5 一样。', demo: { type: 'calc', a: 6, b: 3, op: '+' } }
    ],
    game: {
      type: 'calc',
      title: '口算小游戏',
      questions: [
        { type: 'calc', a: 6, b: 2, op: '+', options: ['7', '8', '9'], answer: 1 },
        { type: 'calc', a: 9, b: 4, op: '-', options: ['4', '5', '6'], answer: 1 },
        { type: 'calc', a: 7, b: 3, op: '+', options: ['9', '10', '11'], answer: 1 }
      ]
    },
    quiz: [
      { type: 'calc', a: 8, b: 5, op: '-', q: '算一算', options: ['2', '3', '4'], answer: 1 },
      { type: 'count', shape: 'circle', count: 10, q: '数一数', options: ['9', '10', '11'], answer: 1 },
      { type: 'calc', a: 5, b: 5, op: '+', q: '算一算', options: ['9', '10', '11'], answer: 1 }
    ]
  },
  {
    id: 6,
    name: '11～20 各数的认识',
    sub: '数数 · 数位 · 大小',
    color: '#B07CD6',
    lessons: [
      { title: '数到 20', text: '十个一是十，十个十是一百。11～19 都由“1 个十和几个一”组成。', demo: { type: 'count', shape: 'circle', count: 13 } },
      { title: '个位和十位', text: '右边第一位是个位，第二位是十位。15 表示 1 个十和 5 个一。', demo: { type: 'calc', a: 10, b: 5, op: '+' } }
    ],
    game: {
      type: 'count',
      title: '数小棒小游戏',
      questions: [
        { type: 'count', shape: 'stick', count: 12, options: ['11', '12', '13'], answer: 1 },
        { type: 'count', shape: 'stick', count: 17, options: ['16', '17', '18'], answer: 1 },
        { type: 'count', shape: 'stick', count: 20, options: ['19', '20', '21'], answer: 1 }
      ]
    },
    quiz: [
      { type: 'calc', a: 10, b: 8, op: '+', q: '10 加几？', options: ['17', '18', '19'], answer: 1 },
      { type: 'count', shape: 'circle', count: 15, q: '数一数', options: ['14', '15', '16'], answer: 1 },
      { type: 'calc', a: 10, b: 10, op: '+', q: '10 加 10 等于几？', options: ['19', '20', '21'], answer: 1 }
    ]
  },
  {
    id: 7,
    name: '认识钟表',
    sub: '认识整时',
    color: '#C9823B',
    lessons: [
      { title: '钟面', text: '钟面有 12 个数，短针是时针，长针是分针。分针指向 12 就是“整时”。', demo: { type: 'clock', hour: 7 } },
      { title: '读时间', text: '时针指向几，就是几时。比如时针指 8、分针指 12，是 8 时。', demo: { type: 'clock', hour: 9 } }
    ],
    game: {
      type: 'clock',
      title: '认时间小游戏',
      questions: [
        { type: 'clock', hour: 8, options: ['7时', '8时', '9时'], answer: 1 },
        { type: 'clock', hour: 3, options: ['2时', '3时', '4时'], answer: 1 },
        { type: 'clock', hour: 12, options: ['11时', '12时', '1时'], answer: 1 }
      ]
    },
    quiz: [
      { type: 'clock', hour: 6, q: '现在是几时？', options: ['5时', '6时', '7时'], answer: 1 },
      { type: 'clock', hour: 10, q: '现在是几时？', options: ['9时', '10时', '11时'], answer: 1 },
      { type: 'clock', hour: 1, q: '现在是几时？', options: ['12时', '1时', '2时'], answer: 1 }
    ]
  },
  {
    id: 8,
    name: '20 以内的进位加法',
    sub: '凑十法',
    color: '#E08E45',
    lessons: [
      { title: '凑十法', text: '算 9+5 时，把 5 分成 1 和 4，9+1=10，10+4=14。', demo: { type: 'calc', a: 9, b: 5, op: '+' } },
      { title: '练习进位', text: '8+6：把 6 分成 2 和 4，8+2=10，10+4=14。', demo: { type: 'calc', a: 8, b: 6, op: '+' } }
    ],
    game: {
      type: 'calc',
      title: '凑十小游戏',
      questions: [
        { type: 'calc', a: 9, b: 4, op: '+', options: ['12', '13', '14'], answer: 1 },
        { type: 'calc', a: 8, b: 5, op: '+', options: ['12', '13', '14'], answer: 1 },
        { type: 'calc', a: 7, b: 6, op: '+', options: ['12', '13', '14'], answer: 1 }
      ]
    },
    quiz: [
      { type: 'calc', a: 9, b: 7, op: '+', q: '算一算', options: ['15', '16', '17'], answer: 1 },
      { type: 'calc', a: 8, b: 8, op: '+', q: '算一算', options: ['15', '16', '17'], answer: 1 },
      { type: 'calc', a: 6, b: 9, op: '+', q: '算一算', options: ['14', '15', '16'], answer: 1 }
    ]
  },
  {
    id: 9,
    name: '总复习',
    sub: '综合练习',
    color: '#D98A3D',
    lessons: [
      { title: '数的认识', text: '从 0 数到 20，知道谁大谁小，会读会写。', demo: { type: 'count', shape: 'star', count: 11 } },
      { title: '加减法', text: '20 以内的加法和减法都要算得又对又快。', demo: { type: 'calc', a: 12, b: 5, op: '-' } }
    ],
    game: {
      type: 'calc',
      title: '综合小游戏',
      questions: [
        { type: 'calc', a: 11, b: 4, op: '-', options: ['6', '7', '8'], answer: 1 },
        { type: 'calc', a: 7, b: 8, op: '+', options: ['14', '15', '16'], answer: 1 },
        { type: 'count', shape: 'circle', count: 14, options: ['13', '14', '15'], answer: 1 }
      ]
    },
    quiz: [
      { type: 'calc', a: 13, b: 6, op: '-', q: '算一算', options: ['6', '7', '8'], answer: 1 },
      { type: 'shape', shapeKey: 'cylinder', q: '这个是什么？', options: ['正方体', '长方体', '圆柱', '球'], answer: 2 },
      { type: 'clock', hour: 5, q: '现在是几时？', options: ['4时', '5时', '6时'], answer: 1 }
    ]
  }
];

// 供 app.js 使用
window.UNITS = UNITS;
