// 人教版 PEP 小学英语五年级上册 · 教材数据
// ⚠️ 单元与词汇依据人教版 PEP 五年级上册（广西多数学校使用）。
//    若本校使用外研版等其他版本，只需改写本文件的 units / words / questions 即可，程序逻辑不用动。
// 题目结构统一：{ type, ...参数, options:[], answer:正确项下标 }
// type 取值：
//   word   中→英选择（给出中文，选英文）      参数 en
//   w2c    英→中选择（给出英文，选中文）      参数 en
//   listen 听发音选词（不显示单词，播放读音）  参数 en
//   spell  拼写填空（给出中文，输入英文单词）  参数 en, cn

const UNITS = [
  {
    id: 1,
    name: "Unit 1 What's he like?",
    cn: '描述人物性格',
    color: '#FF9F43',
    words: [
      { en: 'old', cn: '年老的', ph: '/əʊld/', ex: 'My grandpa is old.' },
      { en: 'young', cn: '年轻的', ph: '/jʌŋ/', ex: 'My aunt is young.' },
      { en: 'funny', cn: '滑稽的', ph: '/ˈfʌni/', ex: 'Mr Young is funny.' },
      { en: 'kind', cn: '亲切的', ph: '/kaɪnd/', ex: 'My teacher is kind.' },
      { en: 'strict', cn: '严格的', ph: '/strɪkt/', ex: 'Is he strict? Yes, he is.' },
      { en: 'polite', cn: '有礼貌的', ph: '/pəˈlaɪt/', ex: 'She is polite.' },
      { en: 'hard-working', cn: '工作努力的', ph: '/ˌhɑːd ˈwɜːkɪŋ/', ex: 'He is hard-working.' },
      { en: 'helpful', cn: '乐于助人的', ph: '/ˈhelpfl/', ex: 'Amy is helpful at home.' },
      { en: 'clever', cn: '聪明的', ph: '/ˈklevə/', ex: 'The boy is clever.' },
      { en: 'shy', cn: '害羞的', ph: '/ʃaɪ/', ex: 'Don\'t be shy!' }
    ],
    lessons: [
      { title: '问性格：What\'s he like?', text: '想知道某人是什么样的人，用 What\'s he like? 提问，回答用 He\'s + 形容词。', demo: { type: 'word', en: 'kind' } },
      { title: '重点句型 Is he strict?', text: '一般疑问句：Is he strict? 肯定回答 Yes, he is. 否定回答 No, he isn\'t.', demo: { type: 'sentence', text: "What's he like? — He's funny and kind." } }
    ],
            game: {
      title: '单词小游戏',
      questions: [
        { type: 'word', en: 'young', q: '“年轻的”英文是？', options: ['young', 'shy', 'clever'], answer: 0 },
        { type: 'w2c', en: 'clever', q: 'clever 是什么意思？', options: ['年轻的', '聪明的', '亲切的'], answer: 1 },
        { type: 'listen', en: 'shy', q: '听发音，选出你听到的单词', options: ['old', 'shy', 'young'], answer: 1 },
        { type: 'word', en: 'polite', q: '“有礼貌的”英文是？', options: ['helpful', 'polite', 'hard-working'], answer: 1 },
        { type: 'w2c', en: 'helpful', q: 'helpful 是什么意思？', options: ['有礼貌的', '严格的', '乐于助人的'], answer: 2 },
        { type: 'listen', en: 'old', q: '听发音，选出你听到的单词', options: ['polite', 'old', 'clever'], answer: 1 },
        { type: 'word', en: 'funny', q: '“滑稽的”英文是？', options: ['young', 'funny', 'strict'], answer: 1 },
        { type: 'w2c', en: 'kind', q: 'kind 是什么意思？', options: ['滑稽的', '严格的', '亲切的'], answer: 2 },
        { type: 'listen', en: 'strict', q: '听发音，选出你听到的单词', options: ['strict', 'young', 'shy'], answer: 0 },
        { type: 'spell', en: 'hard-working', cn: '工作努力的', q: '根据中文拼写单词' }
      ]
    },
    quiz: [
      { type: 'word', en: 'hard-working', q: '“工作努力的”英文是？', options: ['hard-working', 'helpful', 'clever'], answer: 0 },
      { type: 'spell', en: 'polite', cn: '有礼貌的', q: '根据中文拼写单词' },
      { type: 'w2c', en: 'shy', q: 'shy 是什么意思？', options: ['害羞的', '聪明的', '严格的'], answer: 0 }
    ]
  },
  {
    id: 2,
    name: 'Unit 2 My week',
    cn: '星期与日常活动',
    color: '#FFC93C',
    words: [
      { en: 'Monday', cn: '星期一', ph: '/ˈmʌndeɪ/', ex: 'We have PE on Monday.' },
      { en: 'Tuesday', cn: '星期二', ph: '/ˈtjuːzdeɪ/', ex: 'I have art on Tuesday.' },
      { en: 'Wednesday', cn: '星期三', ph: '/ˈwenzdeɪ/', ex: 'What do you do on Wednesday?' },
      { en: 'Thursday', cn: '星期四', ph: '/ˈθɜːzdeɪ/', ex: 'Thursday is my favourite day.' },
      { en: 'Friday', cn: '星期五', ph: '/ˈfraɪdeɪ/', ex: 'We go home on Friday.' },
      { en: 'Saturday', cn: '星期六', ph: '/ˈsætədeɪ/', ex: 'I play sports on Saturday.' },
      { en: 'Sunday', cn: '星期日', ph: '/ˈsʌndeɪ/', ex: 'Sunday is a holiday.' },
      { en: 'do homework', cn: '做作业', ph: '', ex: 'I do homework after school.' },
      { en: 'watch TV', cn: '看电视', ph: '', ex: 'Do you watch TV at night?' },
      { en: 'read books', cn: '读书', ph: '', ex: 'I often read books.' },
      { en: 'play sports', cn: '做运动', ph: '', ex: 'They play sports every day.' },
      { en: 'wash my clothes', cn: '洗衣服', ph: '', ex: 'I wash my clothes on Sunday.' }
    ],
    lessons: [
      { title: '星期表达', text: '一周七天：Monday、Tuesday、Wednesday、Thursday、Friday、Saturday、Sunday，首字母要大写。', demo: { type: 'word', en: 'Wednesday' } },
      { title: '问课程与活动', text: 'What do you have on Mondays? 问上什么课；What do you do on Sundays? 问做什么事。', demo: { type: 'sentence', text: 'What do you do on Sundays? — I often read books.' } }
    ],
            game: {
      title: '星期小游戏',
      questions: [
        { type: 'word', en: 'watch TV', q: '“看电视”英文是？', options: ['Sunday', 'do homework', 'watch TV'], answer: 2 },
        { type: 'w2c', en: 'wash my clothes', q: 'wash my clothes 是什么意思？', options: ['读书', '洗衣服', '做运动'], answer: 1 },
        { type: 'listen', en: 'Friday', q: '听发音，选出你听到的单词', options: ['wash my clothes', 'read books', 'Friday'], answer: 2 },
        { type: 'word', en: 'read books', q: '“读书”英文是？', options: ['read books', 'Wednesday', 'watch TV'], answer: 0 },
        { type: 'w2c', en: 'Tuesday', q: 'Tuesday 是什么意思？', options: ['星期六', '星期二', '做作业'], answer: 1 },
        { type: 'listen', en: 'play sports', q: '听发音，选出你听到的单词', options: ['read books', 'Saturday', 'play sports'], answer: 2 },
        { type: 'word', en: 'Wednesday', q: '“星期三”英文是？', options: ['Wednesday', 'read books', 'watch TV'], answer: 0 },
        { type: 'w2c', en: 'Monday', q: 'Monday 是什么意思？', options: ['星期一', '洗衣服', '看电视'], answer: 0 },
        { type: 'listen', en: 'do homework', q: '听发音，选出你听到的单词', options: ['watch TV', 'play sports', 'do homework'], answer: 2 },
        { type: 'spell', en: 'Thursday', cn: '星期四', q: '根据中文拼写单词' }
      ]
    },
    quiz: [
      { type: 'word', en: 'do homework', q: '“做作业”英文是？', options: ['do homework', 'read books', 'watch TV'], answer: 0 },
      { type: 'spell', en: 'Saturday', cn: '星期六', q: '根据中文拼写单词' },
      { type: 'w2c', en: 'Sunday', q: 'Sunday 是星期几？', options: ['星期日', '星期六', '星期一'], answer: 0 }
    ]
  },
  {
    id: 3,
    name: 'Unit 3 What would you like?',
    cn: '食物与饮料',
    color: '#FF6B9D',
    words: [
      { en: 'sandwich', cn: '三明治', ph: '/ˈsænwɪdʒ/', ex: 'I\'d like a sandwich.' },
      { en: 'salad', cn: '沙拉', ph: '/ˈsæləd/', ex: 'The salad is fresh.' },
      { en: 'hamburger', cn: '汉堡包', ph: '/ˈhæmbɜːɡə/', ex: 'He likes hamburgers.' },
      { en: 'ice cream', cn: '冰淇淋', ph: '/ˌaɪs ˈkriːm/', ex: 'Ice cream is sweet.' },
      { en: 'tea', cn: '茶', ph: '/tiː/', ex: 'Would you like some tea?' },
      { en: 'fresh', cn: '新鲜的', ph: '/freʃ/', ex: 'The fish is fresh.' },
      { en: 'healthy', cn: '健康的', ph: '/ˈhelθi/', ex: 'Vegetables are healthy.' },
      { en: 'delicious', cn: '美味的', ph: '/dɪˈlɪʃəs/', ex: 'The soup is delicious.' },
      { en: 'hot', cn: '辣的；热的', ph: '/hɒt/', ex: 'The noodles are hot.' },
      { en: 'sweet', cn: '甜的', ph: '/swiːt/', ex: 'The cake is sweet.' }
    ],
    lessons: [
      { title: '礼貌点餐', text: '询问对方想吃什么：What would you like to eat? 回答：I\'d like a sandwich, please.', demo: { type: 'word', en: 'sandwich' } },
      { title: '描述食物', text: '用 fresh / healthy / delicious / hot / sweet 等形容词描述食物的味道。', demo: { type: 'sentence', text: "What would you like to drink? — I'd like some tea." } }
    ],
            game: {
      title: '食物小游戏',
      questions: [
        { type: 'word', en: 'delicious', q: '“美味的”英文是？', options: ['ice cream', 'sandwich', 'delicious'], answer: 2 },
        { type: 'w2c', en: 'healthy', q: 'healthy 是什么意思？', options: ['健康的', '冰淇淋', '三明治'], answer: 0 },
        { type: 'listen', en: 'tea', q: '听发音，选出你听到的单词', options: ['tea', 'sandwich', 'healthy'], answer: 0 },
        { type: 'word', en: 'salad', q: '“沙拉”英文是？', options: ['ice cream', 'salad', 'delicious'], answer: 1 },
        { type: 'w2c', en: 'ice cream', q: 'ice cream 是什么意思？', options: ['辣的；热的', '茶', '冰淇淋'], answer: 2 },
        { type: 'listen', en: 'hot', q: '听发音，选出你听到的单词', options: ['hot', 'hamburger', 'fresh'], answer: 0 },
        { type: 'word', en: 'hamburger', q: '“汉堡包”英文是？', options: ['hamburger', 'fresh', 'ice cream'], answer: 0 },
        { type: 'w2c', en: 'sweet', q: 'sweet 是什么意思？', options: ['新鲜的', '茶', '甜的'], answer: 2 },
        { type: 'listen', en: 'fresh', q: '听发音，选出你听到的单词', options: ['fresh', 'sandwich', 'delicious'], answer: 0 },
        { type: 'spell', en: 'sandwich', cn: '三明治', q: '根据中文拼写单词' }
      ]
    },
    quiz: [
      { type: 'word', en: 'salad', q: '“沙拉”英文是？', options: ['salad', 'tea', 'ice cream'], answer: 0 },
      { type: 'spell', en: 'healthy', cn: '健康的', q: '根据中文拼写单词' },
      { type: 'w2c', en: 'sweet', q: 'sweet 是什么意思？', options: ['甜的', '辣的', '新鲜的'], answer: 0 }
    ]
  },
  {
    id: 4,
    name: 'Unit 4 What can you do?',
    cn: '能力与才艺',
    color: '#5FC97A',
    words: [
      { en: 'sing English songs', cn: '唱英文歌', ph: '', ex: 'I can sing English songs.' },
      { en: 'do kung fu', cn: '练功夫', ph: '', ex: 'Can you do kung fu?' },
      { en: 'play the pipa', cn: '弹琵琶', ph: '', ex: 'She can play the pipa.' },
      { en: 'dance', cn: '跳舞', ph: '/dɑːns/', ex: 'I can dance.' },
      { en: 'draw cartoons', cn: '画漫画', ph: '', ex: 'He can draw cartoons.' },
      { en: 'cook', cn: '做饭', ph: '/kʊk/', ex: 'My mother can cook.' },
      { en: 'swim', cn: '游泳', ph: '/swɪm/', ex: 'Can you swim? Yes, I can.' },
      { en: 'play basketball', cn: '打篮球', ph: '', ex: 'They play basketball after school.' },
      { en: 'speak English', cn: '说英语', ph: '', ex: 'I can speak English.' },
      { en: 'play ping-pong', cn: '打乒乓球', ph: '', ex: 'We play ping-pong on Sunday.' }
    ],
    lessons: [
      { title: '表达能力 can', text: 'I can + 动词原形 表示“我会……”；否定用 I can\'t。', demo: { type: 'word', en: 'swim' } },
      { title: '询问能力', text: 'Can you ...? 你会……吗？肯定回答 Yes, I can. 否定回答 No, I can\'t.', demo: { type: 'sentence', text: 'What can you do? — I can do kung fu.' } }
    ],
            game: {
      title: '才艺小游戏',
      questions: [
        { type: 'word', en: 'sing English songs', q: '“唱英文歌”英文是？', options: ['sing English songs', 'play ping-pong', 'swim'], answer: 0 },
        { type: 'w2c', en: 'cook', q: 'cook 是什么意思？', options: ['弹琵琶', '做饭', '游泳'], answer: 1 },
        { type: 'listen', en: 'do kung fu', q: '听发音，选出你听到的单词', options: ['draw cartoons', 'do kung fu', 'play basketball'], answer: 1 },
        { type: 'word', en: 'speak English', q: '“说英语”英文是？', options: ['dance', 'do kung fu', 'speak English'], answer: 2 },
        { type: 'w2c', en: 'play the pipa', q: 'play the pipa 是什么意思？', options: ['打篮球', '说英语', '弹琵琶'], answer: 2 },
        { type: 'listen', en: 'swim', q: '听发音，选出你听到的单词', options: ['play ping-pong', 'swim', 'cook'], answer: 1 },
        { type: 'word', en: 'dance', q: '“跳舞”英文是？', options: ['play the pipa', 'speak English', 'dance'], answer: 2 },
        { type: 'w2c', en: 'play ping-pong', q: 'play ping-pong 是什么意思？', options: ['弹琵琶', '画漫画', '打乒乓球'], answer: 2 },
        { type: 'listen', en: 'draw cartoons', q: '听发音，选出你听到的单词', options: ['draw cartoons', 'do kung fu', 'dance'], answer: 0 },
        { type: 'spell', en: 'play basketball', cn: '打篮球', q: '根据中文拼写单词' }
      ]
    },
    quiz: [
      { type: 'word', en: 'play the pipa', q: '“弹琵琶”英文是？', options: ['play the pipa', 'play ping-pong', 'draw cartoons'], answer: 0 },
      { type: 'spell', en: 'cook', cn: '做饭', q: '根据中文拼写单词' },
      { type: 'w2c', en: 'speak English', q: 'speak English 是什么意思？', options: ['说英语', '唱英文歌', '打篮球'], answer: 0 }
    ]
  },
  {
    id: 5,
    name: 'Unit 5 There is a big bed',
    cn: '家具与方位',
    color: '#B07CD6',
    words: [
      { en: 'clock', cn: '时钟', ph: '/klɒk/', ex: 'There is a clock on the wall.' },
      { en: 'plant', cn: '植物', ph: '/plɑːnt/', ex: 'The plant is near the window.' },
      { en: 'bottle', cn: '瓶子', ph: '/ˈbɒtl/', ex: 'There is a bottle on the desk.' },
      { en: 'water bottle', cn: '水瓶', ph: '', ex: 'My water bottle is blue.' },
      { en: 'bike', cn: '自行车', ph: '/baɪk/', ex: 'There is a bike behind the door.' },
      { en: 'photo', cn: '照片', ph: '/ˈfəʊtəʊ/', ex: 'There are two photos.' },
      { en: 'in front of', cn: '在……前面', ph: '', ex: 'The bike is in front of the house.' },
      { en: 'between', cn: '在……之间', ph: '/bɪˈtwiːn/', ex: 'It is between the two beds.' },
      { en: 'above', cn: '在……上方', ph: '/əˈbʌv/', ex: 'The clock is above the bed.' },
      { en: 'beside', cn: '在……旁边', ph: '/bɪˈsaɪd/', ex: 'The plant is beside the desk.' },
      { en: 'behind', cn: '在……后面', ph: '/bɪˈhaɪnd/', ex: 'The cat is behind the door.' }
    ],
    lessons: [
      { title: 'There is / There are', text: 'There is + 单数名词，There are + 复数名词，表示“某处有某物”。', demo: { type: 'word', en: 'clock' } },
      { title: '方位介词', text: 'in front of 在…前面，behind 在…后面，between 在…之间，above 在…上方，beside 在…旁边。', demo: { type: 'sentence', text: 'There is a bike in front of the house.' } }
    ],
            game: {
      title: '方位小游戏',
      questions: [
        { type: 'word', en: 'above', q: '“在……上方”英文是？', options: ['above', 'in front of', 'photo'], answer: 0 },
        { type: 'w2c', en: 'bike', q: 'bike 是什么意思？', options: ['照片', '植物', '自行车'], answer: 2 },
        { type: 'listen', en: 'clock', q: '听发音，选出你听到的单词', options: ['bike', 'photo', 'clock'], answer: 2 },
        { type: 'word', en: 'photo', q: '“照片”英文是？', options: ['clock', 'photo', 'bike'], answer: 1 },
        { type: 'w2c', en: 'bottle', q: 'bottle 是什么意思？', options: ['在……前面', '自行车', '瓶子'], answer: 2 },
        { type: 'listen', en: 'water bottle', q: '听发音，选出你听到的单词', options: ['water bottle', 'bottle', 'bike'], answer: 0 },
        { type: 'word', en: 'plant', q: '“植物”英文是？', options: ['between', 'bottle', 'plant'], answer: 2 },
        { type: 'w2c', en: 'between', q: 'between 是什么意思？', options: ['在……之间', '在……前面', '在……旁边'], answer: 0 },
        { type: 'listen', en: 'behind', q: '听发音，选出你听到的单词', options: ['bottle', 'behind', 'photo'], answer: 1 },
        { type: 'spell', en: 'in front of', cn: '在……前面', q: '根据中文拼写单词' }
      ]
    },
    quiz: [
      { type: 'word', en: 'photo', q: '“照片”英文是？', options: ['photo', 'plant', 'bottle'], answer: 0 },
      { type: 'spell', en: 'between', cn: '在……之间', q: '根据中文拼写单词' },
      { type: 'w2c', en: 'behind', q: 'behind 是什么意思？', options: ['在……后面', '在……前面', '在……旁边'], answer: 0 }
    ]
  },
  {
    id: 6,
    name: 'Unit 6 In a nature park',
    cn: '自然公园',
    color: '#C9823B',
    words: [
      { en: 'forest', cn: '森林', ph: '/ˈfɒrɪst/', ex: 'There is a forest in the park.' },
      { en: 'river', cn: '河流', ph: '/ˈrɪvə/', ex: 'The river is long.' },
      { en: 'lake', cn: '湖泊', ph: '/leɪk/', ex: 'There is a lake in the park.' },
      { en: 'mountain', cn: '高山', ph: '/ˈmaʊntən/', ex: 'The mountain is high.' },
      { en: 'hill', cn: '小山', ph: '/hɪl/', ex: 'There is a hill near the village.' },
      { en: 'tree', cn: '树', ph: '/triː/', ex: 'There are many trees.' },
      { en: 'bridge', cn: '桥', ph: '/brɪdʒ/', ex: 'There is a bridge over the river.' },
      { en: 'building', cn: '建筑物', ph: '/ˈbɪldɪŋ/', ex: 'The building is tall.' },
      { en: 'village', cn: '村庄', ph: '/ˈvɪlɪdʒ/', ex: 'There is a small village.' },
      { en: 'house', cn: '房子', ph: '/haʊs/', ex: 'My house is near the lake.' },
      { en: 'sky', cn: '天空', ph: '/skaɪ/', ex: 'The sky is blue.' },
      { en: 'cloud', cn: '云', ph: '/klaʊd/', ex: 'There are white clouds.' }
    ],
    lessons: [
      { title: 'Is there a ...?', text: 'Is there a river in the park? 肯定 Yes, there is. 否定 No, there isn\'t.', demo: { type: 'word', en: 'forest' } },
      { title: 'Are there any ...?', text: '问复数：Are there any tall buildings? 肯定 Yes, there are. 否定 No, there aren\'t.', demo: { type: 'sentence', text: 'Is there a lake in the nature park? — Yes, there is.' } }
    ],
            game: {
      title: '自然小游戏',
      questions: [
        { type: 'word', en: 'building', q: '“建筑物”英文是？', options: ['building', 'cloud', 'bridge'], answer: 0 },
        { type: 'w2c', en: 'forest', q: 'forest 是什么意思？', options: ['云', '房子', '森林'], answer: 2 },
        { type: 'listen', en: 'cloud', q: '听发音，选出你听到的单词', options: ['village', 'cloud', 'lake'], answer: 1 },
        { type: 'word', en: 'bridge', q: '“桥”英文是？', options: ['lake', 'sky', 'bridge'], answer: 2 },
        { type: 'w2c', en: 'lake', q: 'lake 是什么意思？', options: ['桥', '湖泊', '森林'], answer: 1 },
        { type: 'listen', en: 'hill', q: '听发音，选出你听到的单词', options: ['bridge', 'hill', 'mountain'], answer: 1 },
        { type: 'word', en: 'tree', q: '“树”英文是？', options: ['house', 'forest', 'tree'], answer: 2 },
        { type: 'w2c', en: 'sky', q: 'sky 是什么意思？', options: ['天空', '村庄', '云'], answer: 0 },
        { type: 'listen', en: 'house', q: '听发音，选出你听到的单词', options: ['river', 'house', 'bridge'], answer: 1 },
        { type: 'spell', en: 'mountain', cn: '高山', q: '根据中文拼写单词' }
      ]
    },
    quiz: [
      { type: 'word', en: 'bridge', q: '“桥”英文是？', options: ['bridge', 'tree', 'cloud'], answer: 0 },
      { type: 'spell', en: 'river', cn: '河流', q: '根据中文拼写单词' },
      { type: 'w2c', en: 'cloud', q: 'cloud 是什么意思？', options: ['云', '天空', '湖泊'], answer: 0 }
    ]
  }
];

// ---------- 词汇配图 ----------
// AI 生成插画，放在 img/ 目录。键 = 单词（与上面 words 里的 en 一致）。
// 没配图的单词会自动不显示图片，功能不受影响。
// 想换图：用同名文件覆盖 img/ 里那张即可。想给新词配图：这里加一行 "'单词': 'img/文件名.jpg',"
const WORD_IMAGES = {
  // Unit 1 描述人物性格
  'old': 'img/old.jpg',
  'young': 'img/young.jpg',
  'funny': 'img/funny.jpg',
  'kind': 'img/kind.jpg',
  // Unit 2 星期与日常活动
  'do homework': 'img/homework.jpg',
  'watch TV': 'img/watchtv.jpg',
  'read books': 'img/readbooks.jpg',
  'play sports': 'img/playsports.jpg',
  // Unit 3 食物与饮料
  'sandwich': 'img/sandwich.jpg',
  'salad': 'img/salad.jpg',
  'hamburger': 'img/hamburger.jpg',
  'ice cream': 'img/icecream.jpg',
  // Unit 4 能力与才艺
  'swim': 'img/swim.jpg',
  'dance': 'img/dance.jpg',
  'cook': 'img/cook.jpg',
  'play basketball': 'img/basketball.jpg',
  // Unit 5 家具与方位
  'clock': 'img/clock.jpg',
  'plant': 'img/plant.jpg',
  'bottle': 'img/bottle.jpg',
  'bike': 'img/bike.jpg',
  // Unit 6 自然公园
  'forest': 'img/forest.jpg',
  'river': 'img/river.jpg',
  'mountain': 'img/mountain.jpg',
  'bridge': 'img/bridge.jpg'
};

// 供 app.js 使用
window.UNITS = UNITS;
window.WORD_IMAGES = WORD_IMAGES;
