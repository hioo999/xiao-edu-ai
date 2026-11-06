// object.js —— 物品识别
// 优先：用户自定义 Teachable Machine 模型（vendor/tm-model/，认你自己的卡片，准）
// 兜底：通用 EfficientNet（ImageNet，认常见水果/动物/文具）
// 改为「实时识别」：classifyVideo() 每帧返回最可能的 3 个 [{name, score}]，
// 由上层做「稳定缓冲 + 置信门槛」，低于门槛不给确定结论，只提示「靠近/换角度」。

import { getVision, getFileset, modelPath, createModel, withTimeout } from './mediapipe.js';

let classifier = null; // 通用 efficientnet（VIDEO 模式，实时）
let tmModel = null;    // 自定义 TM 模型

const TM_DIR = new URL('../vendor/tm-model/', import.meta.url).href;

// 置信度门槛：低于此值视为「看不清」，不给确定结论（避免 12% 也当成果显示）
export const MIN_CONF = 0.30;

// ImageNet 常见类别 → 中文（命中即显示中文；覆盖不到的保留英文，但门槛会先拦掉低置信）
const ZH = {
  // 水果
  apple: '苹果', 'banana': '香蕉', 'orange': '橙子', lemon: '柠檬', pineapple: '菠萝',
  strawberry: '草莓', pear: '梨', peach: '桃子', 'nectarine': '油桃', grape: '葡萄',
  watermelon: '西瓜', mango: '芒果', pomegranate: '石榴', 'jackfruit': '菠萝蜜',
  'fig, fig': '无花果', 'date, date': '枣', plum: '李子', cherry: '樱桃', 'custard apple': '番荔枝',
  'pomegranate': '石榴', 'guava': '番石榴', 'kiwi, kiwi fruit': '猕猴桃', 'lime': '青柠',
  'cantaloupe': '哈密瓜', 'honeydew': '蜜瓜', 'orange, orange': '橙子', 'tangerine': '橘子',
  'pineapple, ananas': '菠萝', 'strawberry': '草莓', 'banana, banana': '香蕉',
  // 蔬菜
  cucumber: '黄瓜', 'bell pepper': '青椒', 'bell pepper, pepper': '甜椒', carrot: '胡萝卜',
  mushroom: '蘑菇', broccoli: '西兰花', 'cauliflower': '花菜', 'cabbage': '卷心菜',
  'potato': '土豆', 'sweet potato': '红薯', tomato: '番茄', 'ear, ear of corn': '玉米',
  'zucchini, courgette': '西葫芦', 'cucumber, cuke': '黄瓜', 'artichoke': '洋蓟', 'onion': '洋葱',
  'garlic': '大蒜', 'ginger': '姜', 'lettuce': '生菜', 'spinach': '菠菜', 'pepper, capsicum': '辣椒',
  'pumpkin, autumn pumpkin': '南瓜', 'broccoli': '西兰花', 'mushroom': '蘑菇',
  'head cabbage': '包菜', 'cardoon': '刺菜蓟', 'spaghetti squash': '笋瓜',
  // 动物
  cat: '猫', 'tabby, tabby cat': '斑猫', dog: '狗', 'golden retriever': '金毛犬', 'labrador retriever': '拉布拉多',
  'german shepherd': '德国牧羊犬', 'poodle': '贵宾犬', 'beagle': '比格犬', 'boxer': '拳师犬',
  rabbit: '兔子', 'hamster': '仓鼠', guinea: '豚鼠', bird: '鸟', chicken: '鸡', 'cock': '公鸡',
  hen: '母鸡', duck: '鸭', 'goose': '鹅', turkey: '火鸡', 'parrot': '鹦鹉', 'macaw': '金刚鹦鹉',
  'ostrich': '鸵鸟', 'peacock': '孔雀', 'penguin': '企鹅', 'owl': '猫头鹰', 'eagle': '鹰',
  horse: '马', 'zebra': '斑马', 'donkey': '驴', cow: '牛', 'ox': '公牛', sheep: '羊',
  'ram, tup': '公羊', pig: '猪', 'wild boar': '野猪', goat: '山羊', 'bison': '野牛',
  'buffalo, american bison': '美洲野牛', elephant: '大象', bear: '熊', 'polar bear': '北极熊',
  'grizzly, grizzly bear': '灰熊', lion: '狮子', tiger: '老虎', 'jaguar': '美洲豹',
  leopard: '豹', 'cheetah': '猎豹', monkey: '猴子', 'macaque': '猕猴', 'gorilla': '大猩猩',
  'chimpanzee': '黑猩猩', 'orangutan': '红毛猩猩', panda: '熊猫', 'giant panda': '大熊猫',
  'red panda': '小熊猫', kangaroo: '袋鼠', koala: '考拉', wombat: '袋熊', 'hedgehog': '刺猬',
  squirrel: '松鼠', 'fox': '狐狸', 'skunk': '臭鼬', 'porcupine': '豪猪', 'raccoon': '浣熊',
  'otter': '水獭', 'beaver': '河狸', 'mink': '水貂', 'badger': '獾', 'weasel': '黄鼠狼',
  'dog, dog': '狗', 'cat, cat': '猫', 'rabbit, rabbit': '兔子', 'hare': '野兔',
  'snail': '蜗牛', 'snake': '蛇', 'turtle': '乌龟', 'tortoise': '陆龟', 'lizard': '蜥蜴',
  'chameleon': '变色龙', 'common iguana': '鬣蜥', 'agama': '鬣蜥', 'whiptail': '鞭尾蜥',
  'skink': '石龙子', 'gecko': '壁虎', 'frog': '青蛙', 'tailed frog': '尾蛙', 'tree frog': '树蛙',
  'bullfrog': '牛蛙', 'toad': '蟾蜍', 'newt': '蝾螈', 'salamander': '蝾螈', 'triceratops': '三角龙',
  'dinosaur': '恐龙', 'ladybug': '瓢虫', 'grasshopper': '蚱蜢', 'cricket': '蟋蟀', ' walking stick': '竹节虫',
  'cockroach': '蟑螂', 'mantis': '螳螂', 'dragonfly': '蜻蜓', 'bee': '蜜蜂', 'ant': '蚂蚁',
  'butterfly': '蝴蝶', 'caterpillar': '毛毛虫', 'jellyfish': '水母', 'starfish': '海星',
  'sea urchin': '海胆', 'sea cucumber': '海参', 'snail': '蜗牛', 'conch': '海螺', 'crab': '螃蟹',
  'lobster': '龙虾', 'shrimp': '虾', 'crayfish': '小龙虾', 'octopus': '章鱼', 'squid': '鱿鱼',
  'ray': '鳐鱼', 'hammerhead': '双髻鲨', 'goldfish': '金鱼', 'eel': '鳗鱼', 'puffer': '河豚',
  'stingray': '刺魟', 'anemone fish': '小丑鱼', 'lionfish': '狮子鱼',
  // 文具 / 办公
  pencil: '铅笔', 'ballpoint': '圆珠笔', 'pen': '钢笔', book: '书', notebook: '笔记本',
  ruler: '尺子', eraser: '橡皮', 'rubber eraser': '橡皮', 'crayon': '蜡笔', 'marker': '马克笔',
  'marker pen': '记号笔', 'highlighter': '荧光笔', 'pencil box': '铅笔盒', 'stapler': '订书机',
  'scissors': '剪刀', 'tape': '胶带', 'glue': '胶水', 'compass': '圆规', 'clip': '回形针',
  'abacus': '算盘', 'envelope': '信封', 'mailbag': '邮包', 'poster': '海报', 'book jacket': '书套',
  'notebook, notebook computer': '笔记本电脑', 'laptop': '笔记本电脑', 'desktop computer': '台式电脑',
  'computer keyboard': '键盘', 'mouse, computer': '鼠标', 'joystick': '游戏手柄',
  'web site, website': '网页', 'monitor': '显示器', 'printer': '打印机', 'projector': '投影仪',
  'digital watch': '电子表', 'analog clock': '时钟', 'watch': '手表', 'wall clock': '挂钟',
  'sunglasses': '太阳镜', 'sunglass': '太阳镜', 'mirror': '镜子', 'comb': '梳子',
  'hair slide': '发夹', 'safety pin': '安全别针', 'nail': '钉子',
  // 交通工具
  'school bus': '校车', 'bus': '公交车', 'trolleybus': '无轨电车', 'minibus': '小巴',
  'car': '汽车', 'sports car': '跑车', 'convertible': '敞篷车', 'jeep': '吉普车', 'limousine': '豪华轿车',
  'taxi': '出租车', 'ambulance': '救护车', 'police van': '警车', 'garbage truck': '垃圾车',
  'truck': '卡车', 'pickup': '皮卡', 'trailer truck': '拖挂卡车', 'forklift': '叉车',
  'tractor': '拖拉机', 'motor scooter': '踏板摩托车', 'moped': '轻便摩托', 'motorcycle': '摩托车',
  'bicycle': '自行车', 'tricycle': '三轮车', 'unicycle': '独轮车', 'mountain bike': '山地车',
  'train': '火车', 'steam locomotive': '蒸汽机车', 'bullet train': '高铁', 'subway': '地铁',
  'airplane': '飞机', 'airliner': '客机', 'warplane': '战斗机', 'helicopter': '直升机',
  'balloon': '气球', 'airship': '飞艇', 'kite': '风筝', 'ship': '轮船', 'canoe': '独木舟',
  'speedboat': '快艇', 'lifeboat': '救生艇', 'submarine': '潜艇', 'container ship': '集装箱船',
  'fire engine': '消防车', 'rocket': '火箭', 'space shuttle': '航天飞机', 'parachute': '降落伞',
  'radio': '收音机', 'cellular telephone': '手机', 'mobile phone': '手机', 'pay-phone': '公用电话',
  'remote control': '遥控器', 'IPod': '音乐播放器', 'tape player': '录音机', 'cassette player': '磁带机',
  // 食物 / 饮品
  'pizza': '披萨', 'hamburger': '汉堡', 'cheeseburger': '芝士汉堡', 'hotdog': '热狗',
  'hot dog': '热狗', 'sandwich': '三明治', 'bagel': '贝果', 'pretzel': '扭结面包',
  'bread': '面包', 'French loaf': '法棍', 'croissant': '可颂', 'breakfast': '早餐',
  'cheeseburger': '芝士汉堡', 'taco': '塔可', 'burrito': '墨西哥卷', 'meatloaf': '肉糕',
  'potpie': '肉派', 'chocolate': '巧克力', 'candy': '糖果', 'lollipop': '棒棒糖', 'ice cream': '冰淇淋',
  'ice lolly': '冰棒', 'frozen yogurt': '酸奶冰淇淋', 'ice cream, icecream': '冰淇淋',
  'cup': '杯子', 'coffee mug': '马克杯', 'water bottle': '水壶', 'wine bottle': '酒瓶',
  'beer glass': '啤酒杯', 'cocktail shaker': '调酒器', 'teapot': '茶壶', 'coffeepot': '咖啡壶',
  'espresso maker': '咖啡机', 'measuring cup': '量杯', 'whiskey jug': '酒壶', 'pitcher': '水罐',
  'plate': '盘子', 'rotisserie': '烤肉架', 'frying pan': '煎锅', 'wok': '炒锅', 'caldron': '大锅',
  'spatula': '锅铲', 'ladle': '汤勺', 'fork': '叉子', 'knife': '刀', 'spoon': '勺子',
  'bowl': '碗', 'wooden spoon': '木勺', 'strainer': '漏勺', 'vacuum': '吸尘器', 'refrigerator': '冰箱',
  'microwave': '微波炉', 'dishwasher': '洗碗机', 'toaster': '烤面包机', 'oven': '烤箱',
  'Dutch oven': '铸铁锅', 'crash helmet': '头盔', 'buckle': '带扣',
  // 玩具 / 娱乐
  'teddy, teddy bear': '泰迪熊', 'stuffed animal': '毛绒玩具', 'toy': '玩具', 'doll': '玩偶',
  'ball': '球', 'soccer ball': '足球', 'basketball': '篮球', 'volleyball': '排球', 'tennis ball': '网球',
  'rugby ball': '橄榄球', 'golf ball': '高尔夫球', 'baseball': '棒球', 'ping-pong ball': '乒乓球',
  'yoyo': '悠悠球', 'maraca': '沙锤', 'drum': '鼓', 'guitar': '吉他', 'acoustic guitar': '木吉他',
  'electric guitar': '电吉他', 'violin': '小提琴', 'cello': '大提琴', 'harp': '竖琴', 'piano': '钢琴',
  'upright': '立式钢琴', 'banjo': '班卓琴', 'saxophone': '萨克斯', 'trumpet': '小号',
  'French horn': '法国号', 'trombone': '长号', 'flute': '长笛', 'oboe': '双簧管', 'clarinet': '单簧管',
  'accordion': '手风琴', 'marimba': '马林巴', 'chime': '钟琴', 'gong': '锣', 'bells': '铃',
  'puzzle': '拼图', 'board game': '桌游', 'jigsaw puzzle': '拼图', 'magic cube': '魔方',
  'kazoo': '卡祖笛', 'tambourine': '铃鼓', 'rhythm': '节奏', 'chain': '链条', 'balloon': '气球',
  // 日常 / 服饰 / 家居
  'backpack': '书包', 'purse': '手提包', 'mailbag': '邮包', 'wallet': '钱包', 'umbrella': '雨伞',
  'umbrella, brolly': '雨伞', 'shield': '盾牌', 'sunglasses': '太阳镜', 'sunglass': '太阳镜',
  'shirt': '衬衫', 'jersey': '运动衫', 'sweatshirt': '卫衣', 'cardigan': '开衫', 'coat': '外套',
  'lab coat': '实验服', 'pajama': '睡衣', 'kimono': '和服', 'hood': '兜帽', 'trouser': '裤子',
  'swimsuit': '泳衣', 'sock': '袜子', 'shoe': '鞋', 'running shoe': '跑鞋', 'boot': '靴子',
  'sandal': '凉鞋', 'clog': '木屐', 'cowboy boot': '牛仔靴', 'hair spray': '发胶',
  'hat': '帽子', 'bonnet': '童帽', 'bearskin': '熊皮帽', 'crash helmet': '头盔', 'bicycle-built-for-two': '双人自行车',
  'chair': '椅子', 'folding chair': '折叠椅', 'rocking chair': '摇椅', 'stool': '凳子', 'table': '桌子',
  'desk': '书桌', 'bench': '长凳', 'bookshelf': '书架', 'wardrobe': '衣柜', 'lamp': '台灯',
  'lampshade': '灯罩', 'chandelier': '吊灯', 'candle': '蜡烛', 'lantern': '灯笼', 'mirror': '镜子',
  'window blind': '百叶窗', 'curtain': '窗帘', 'shower curtain': '浴帘', 'toilet': '马桶',
  'toilet seat': '马桶圈', 'sink': '洗手池', 'bathtub': '浴缸', 'soap dispenser': '皂液器',
  'toothbrush': '牙刷', 'hair dryer': '吹风机', 'razor': '剃须刀', 'towel': '毛巾',
  'quill': '羽毛笔', 'feather': '羽毛', ' envelope': '信封', 'diaper': '尿布', 'broom': '扫帚',
  'mop': '拖把', 'bucket': '水桶', 'bottle': '瓶子', 'wine bottle': '酒瓶', 'water bottle': '水壶',
  'flowerpot': '花盆', 'pot': '锅', 'vase': '花瓶', 'planter': '种植箱', 'lighter': '打火机',
  'matchstick': '火柴', 'ashcan': '垃圾桶', 'nail': '钉子', 'screwdriver': '螺丝刀', 'wrench': '扳手',
  'hammer': '锤子', 'plunger': '皮搋子', 'doormat': '门垫', 'rug': '地毯', 'mosquito net': '蚊帐',
  // 自然 / 植物 / 场景
  'daisy': '雏菊', 'sunflower': '向日葵', 'rose': '玫瑰', 'orchid': '兰花', 'tulip': '郁金香',
  'poppy': '罂粟花', 'marigold': '万寿菊', 'daisy': '雏菊', 'bromeliad': '凤梨科植物',
  'pineapple': '菠萝', 'coral': '珊瑚', 'sea anemone': '海葵', 'brain coral': '脑珊瑚',
  'tree': '树', 'pine': '松树', 'palm': '棕榈', 'maple': '枫树', 'willow': '柳树',
  'mushroom': '蘑菇', 'ear': '玉米', 'corn': '玉米', 'straw': '稻草', 'hay': '干草',
  'leaf': '叶子', 'acorn': '橡果', 'hip': '蔷薇果', 'conch': '海螺', 'snail': '蜗牛',
  'ladybug': '瓢虫', 'dragonfly': '蜻蜓', 'butterfly': '蝴蝶', 'bee': '蜜蜂', 'ant': '蚂蚁',
  'mountain': '山', 'alp': '高山', 'cliff': '悬崖', 'valley': '山谷', 'volcano': '火山',
  'lakeside': '湖畔', 'seashore': '海岸', 'promontory': '海角', 'sandbar': '沙洲', 'islet': '小岛',
  'fountain': '喷泉', 'geyser': '间歇泉', 'waterfall': '瀑布', 'grotto': '石窟', 'canyon': '峡谷',
  'ski': '滑雪', 'snowmobile': '雪地摩托', 'igloo': '冰屋', 'yurt': '蒙古包', 'thatched roof': '茅草屋顶',
  'lighthouse': '灯塔', 'fountain pen': '钢笔', 'ballpoint': '圆珠笔', 'cassette': '磁带',
  'vault': '金库', 'cash machine': 'ATM', 'slot': '投币口', 'bank': '银行', 'barometer': '气压计',
  'dome': '穹顶', 'obelisk': '方尖碑', 'monastery': '修道院', 'castle': '城堡', 'palace': '宫殿',
  'suspension bridge': '悬索桥', 'steel arch bridge': '钢拱桥', 'viaduct': '高架桥', 'pier': '码头',
  'breakwater': '防波堤', 'dam': '水坝', 'lock': '船闸', 'turnstile': '旋转栅门', 'turnstile, ticket office': '旋转门',
  'plasmid': '质粒', 'scientific': '科学', 'test tube': '试管', 'flask': '烧瓶',
  'lab coat': '实验服', 'bunsen burner': '本生灯', 'microscope': '显微镜', 'telescope': '望远镜',
  'magnetic compass': '指南针', 'scale': '秤', 'balance': '天平', 'abacus': '算盘',
  // 运动器材
  'tennis racket': '网球拍', 'racket': '球拍', 'baseball bat': '棒球棒', 'golfcart': '高尔夫球车',
  'golf ball': '高尔夫球', 'ski': '滑雪板', 'snowboard': '单板滑雪', 'surfboard': '冲浪板',
  'skateboard': '滑板', 'sled': '雪橇', 'horizontal bar': '单杠', 'parallel bars': '双杠',
  'barbell': '杠铃', 'dumbbell': '哑铃', 'exercise': '健身', 'jump rope': '跳绳',
  // 乐器 / 工具补充
  'sunscreen': '防晒霜', 'lotion': '乳液', 'perfume': '香水', 'lipstick': '口红',
  'face powder': '粉饼', 'nail polish': '指甲油', 'shampoo': '洗发水', 'soap': '肥皂',
  'digital scale': '电子秤', 'analog clock': '时钟', 'digital watch': '电子表', 'stopwatch': '秒表',
  'wallet': '钱包', 'purse': '手提包', 'backpack': '书包', 'sleeping bag': '睡袋',
  'tent': '帐篷', 'camp': '营地', 'torch': '手电', 'flashlight': '手电筒',
};
function mapZh(name) { return ZH[name.toLowerCase()] || null; }

function loadScript(src) {
  return new Promise((res, rej) => {
    if (document.querySelector('script[src="' + src + '"]')) return res();
    const s = document.createElement('script');
    s.src = src;
    s.onload = () => res();
    s.onerror = () => rej(new Error('脚本加载失败：' + src));
    document.head.appendChild(s);
  });
}

async function tmAvailable() {
  try { const r = await fetch(TM_DIR + 'model.json', { method: 'HEAD' }); return r.ok; }
  catch { return false; }
}

export async function initObject() {
  if (classifier || tmModel) return;
  // 1) 有自定义卡片模型 → 用它（认你自己的卡片，准）
  if (await tmAvailable()) {
    try {
      await loadScript(new URL('../vendor/tm/tf.min.js', import.meta.url).href);
      const local = new URL('../vendor/tm/tm-image.min.js', import.meta.url).href;
      const cdn = 'https://cdn.jsdelivr.net/npm/@teachablemachine/image@0.8.5/dist/teachablemachine-image.min.js';
      try { await loadScript(local); } catch (e) { await loadScript(cdn); }
      if (!window.tmImage) throw new Error('tm-image 运行时未就绪');
      tmModel = await window.tmImage.load(TM_DIR + 'model.json', TM_DIR + 'metadata.json');
      return;
    } catch (e) {
      // 自定义模型损坏 / 缺 weights.bin / 运行时缺失 → 回退通用模型，别让整个物品模式崩
      console.warn('[object] 自定义 TM 模型加载失败，回退通用模型：', e);
      tmModel = null;
    }
  }
  // 2) 否则用通用 efficientnet（VIDEO 模式，实时识别）
  const { ImageClassifier } = await getVision();
  const fileset = await getFileset();
  classifier = await withTimeout(
    createModel((delegate) =>
      ImageClassifier.createFromOptions(fileset, {
        baseOptions: { modelAssetPath: modelPath('object'), delegate },
        runningMode: 'VIDEO',
        maxResults: 5,
      })
    ),
    150000,   // 线上服务器带宽有限（约 3Mbps），首次加载模型可能需 30-60 秒
    '识别模型加载超时，请检查网络或 vendor 目录是否完整'
  );
}

// 实时识别：每帧对当前视频帧分类，返回最可能的 3 个 [{name, score}]
// 返回 null 表示模型还没就绪（上层应跳过这一帧）
export async function classifyVideo(video, tsMs) {
  // 自定义模型：直接用你训练的类别名（predict 可接受 video 元素）
  if (tmModel) {
    const preds = await tmModel.predict(video);
    preds.sort((a, b) => b.probability - a.probability);
    return preds.slice(0, 3).map((p) => ({ name: p.className, score: p.probability }));
  }
  if (!classifier) return null;
  const res = classifier.classifyForVideo(video, tsMs);
  const cats = (res.classifications && res.classifications[0] && res.classifications[0].categories) || [];
  cats.sort((a, b) => b.score - a.score);
  if (!cats.length) return [];
  return cats.slice(0, 3).map((c) => ({ name: mapZh(c.categoryName) || c.categoryName, score: c.score }));
}

// 兼容旧接口：拍照定格时复用通用分类器对单张图片分类
export async function classifyImage(img) {
  if (tmModel) {
    const preds = await tmModel.predict(img);
    preds.sort((a, b) => b.probability - a.probability);
    return preds.slice(0, 3).map((p) => ({ name: p.className, score: p.probability }));
  }
  if (!classifier) await initObject();
  if (!classifier) return [];
  const res = await classifier.classify(img);
  const cats = (res.classifications && res.classifications[0] && res.classifications[0].categories) || [];
  cats.sort((a, b) => b.score - a.score);
  if (!cats.length) return [];
  return cats.slice(0, 3).map((c) => ({ name: mapZh(c.categoryName) || c.categoryName, score: c.score }));
}
