"""零成本本地表情建议：不调用任何模型 API。

设计要点（对应"词典判不准怎么办"）：
1. 逐句打分：命中情绪词即计分（按词长加权），命中相似度不够就视为拿不准。
2. 段落平滑：拿不准的句子，改为看它前后若干句的累计情绪——也就是"这一段整体是什么情绪"，
   比单句判断稳得多；只有整段明显偏向某个情绪时才切换表情。
3. 拿不准就保持上一张：既不加分也不乱切，避免突然蹦出哭脸。
4. 结果标 low_confidence，核对界面据此高亮，人工只需扫这些行。
"""

BUCKETS = ('calm', 'joy', 'angry', 'sad', 'surprise', 'shy')

DEFAULT_LABELS = {
    'calm': ('平静', '通常', '基本', '认真', 'normal', '普通', '通常顔', '真顔'),
    'joy': ('微笑', '笑', '喜', '笑顔'),
    'angry': ('生气', '怒', '不満'),
    'sad': ('难过', '悲', '泣', '困'),
    'surprise': ('惊讶', '驚', 'きょとん'),
    'shy': ('害羞', '照', '思案'),
}

LABEL_LEXICON = {
    'calm': ('平静', '通常', '基本', 'normal', '普通', '认真', '真顔', '默认', '待机'),
    'joy': ('微笑', '笑', '喜', '开心', '高兴', '笑顔', '喜笑'),
    'angry': ('生气', '怒', '愤怒', '不满', '不満', '气势'),
    'sad': ('难过', '伤心', '悲', '哭', '泣', '消沉', '低头'),
    'surprise': ('惊讶', '惊', '吃惊', '震', '驚', 'きょとん', '瞪'),
    'shy': ('害羞', '羞', '脸红', '照', '困', '为难', '思案', '挠头'),
}

# 文本侧词典。权重=词长（越长越具体）；calm 不参与加分，它是兜底桶。
TEXT_LEXICON = {
    'joy': ('开心', '高兴', '快乐', '喜欢', '笑', '幸福', '兴奋', '期待', '恭喜', '美好',
            '甜', '愉快', '笑顔', '欣慰', '值得', '真好', '太好了', '感谢', '谢谢'),
    'angry': ('生气', '愤怒', '恼火', '可恶', '混蛋', '怒', '气人', '赌气', '教训', '吵',
              '闭嘴', '住口', '火大', '凭什么'),
    'sad': ('难过', '伤心', '悲伤', '寂寞', '孤独', '哭', '眼泪', '泪', '后悔', '遗憾',
            '可惜', '落寞', '失落', '心疼', '对不起', '抱歉', '消失', '离开', '忘记',
            '分不清', '再也', '回不去', '怀念', '舍不得', '越来越远', '舍不得', '无法',
            '没有办法', '没办法', '失去', '错过', '不再', '不会回来', '渐渐地', '慢慢'),
    'surprise': ('惊讶', '居然', '竟然', '原来', '什么？', '怎么回事', '没想到', '意想不到',
                 '吃惊', '吓', '不得了', '诶', '欸', '难道', '突然'),
    'shy': ('害羞', '脸红', '难为情', '不好意思', '紧张', '心跳', '心动', '慌', '困扰',
            '为难', '犹豫', '纠结', '迟疑', '心慌'),
}

# 弱提示词：只给 1 分。泛指词（"不再""慢慢""忘记"）单独出现不足以判定情绪，
# 否则"不再玩 Galgame 的你"这种中性叙述会被误判成难过。
WEAK_LEXICON = {
    'sad': ('不再', '慢慢', '渐渐地', '无法', '没办法', '没有办法', '忘记', '离开',
            '失去', '错过', '回不去', '越来越远'),
    'joy': ('喜欢', '期待', '值得', '甜'),
    'angry': ('吵', '气人'),
    'surprise': ('原来', '突然', '难道', '诶', '欸'),
    'shy': ('紧张', '慌', '犹豫', '纠结', '迟疑'),
}

_NEGATION = ('不', '没', '别', '无', '非')

# 段落置信线：累计分要领先 1.3 倍，且总量达标，才认为"这一段就是这个情绪"。
WINDOW_RATIO = 1.3
WINDOW_SPAN = 4  # 前后各看几句
# 段落级门槛：绝对分下限 + 每句平均分下限（防止长段落被单个情绪词带偏）。
SEGMENT_MIN_WEIGHT = 4
SEGMENT_MIN_DENSITY = 0.6
# 段落合并：短于此句数的情绪段并入相邻段，避免几秒一换的抖动。
MIN_SEGMENT_ROWS = 4
# 单条视频的切换点上限，防止长稿被切得太碎。
MAX_SWITCHES = 8


def _count(text, word):
    total = 0
    start = 0
    while True:
        index = text.find(word, start)
        if index < 0:
            return total
        start = index + len(word)
        if index > 0 and text[index - 1] in _NEGATION:
            continue
        total += 1


def _score(text, bucket):
    """强词按词长计分，弱提示词固定 1 分，避免泛指词单独左右判断。"""
    total = 0
    for word in TEXT_LEXICON.get(bucket, ()):
        total += _count(text, word) * len(word)
    for word in WEAK_LEXICON.get(bucket, ()):
        total += _count(text, word)
    return total


def _scores(text):
    return {bucket: _score(text, bucket) for bucket in TEXT_LEXICON}


def classify_label(label):
    for bucket, words in LABEL_LEXICON.items():
        if any(word in label for word in words):
            return bucket
    return None


def bucket_default_asset(assets, bucket):
    for a in assets:
        if classify_label(a.get('label', '')) == bucket:
            return a['id']
    for keyword in DEFAULT_LABELS.get(bucket, ()):
        for a in assets:
            if keyword in a.get('label', ''):
                return a['id']
    return None


def default_asset(assets):
    chosen = bucket_default_asset(assets, 'calm')
    if chosen:
        return chosen
    return assets[0]['id'] if assets else None


def _segment_scores(per_row, low, high):
    agg = {bucket: 0 for bucket in TEXT_LEXICON}
    for j in range(low, high):
        for bucket, value in per_row[j].items():
            agg[bucket] += value
    return agg


def _dominant(agg, count=1):
    """段落级取主导情绪：要求"密度"足够，而不只看绝对累计分。

    长段落里偶尔出现一个情绪词（16 句里只有一处"舍不得"）不该让整段变难过，
    所以用 每句平均分 把关：max(4 分, 0.6×句数)。
    """
    best = max(agg.items(), key=lambda kv: (kv[1], -BUCKETS.index(kv[0])))
    need = max(SEGMENT_MIN_WEIGHT, SEGMENT_MIN_DENSITY * count)
    if best[1] < need:
        return None
    rival = max((v for k, v in agg.items() if k != best[0]), default=0)
    return best[0] if best[1] >= rival * WINDOW_RATIO else None


def segments(rows, per_row=None):
    """把整篇稿子切成少量情绪段落：返回 [(起始行, 结束行, 情绪桶)]。

    这是"某一段是什么情绪"的实现：先在滑动窗口内判断，再按最小段落长度
    合并碎片，最后限制总段数，保证立绘是"几段式"而不是"几句一换"。
    """
    count = len(rows)
    if not count:
        return []
    if per_row is None:
        per_row = [_scores(row.get('chinese') or row.get('text') or '') for row in rows]

    # 1) 每句先给一个候选情绪（窗口聚合），拿不准留空。
    guess = []
    for index in range(count):
        low = max(0, index - WINDOW_SPAN)
        high = min(count, index + WINDOW_SPAN + 1)
        guess.append(_dominant(_segment_scores(per_row, low, high), high - low))

    # 2) 切成连续段。
    spans = []
    for index, bucket in enumerate(guess):
        if spans and spans[-1][2] == bucket:
            spans[-1][1] = index + 1
        else:
            spans.append([index, index + 1, bucket])

    # 3) 太短的段并进相邻段：优先并入"边界两侧是同一种"的那个邻居。
    changed = True
    while changed and len(spans) > 1:
        changed = False
        for i, span in enumerate(spans):
            if span[1] - span[0] >= MIN_SEGMENT_ROWS:
                continue
            left = spans[i - 1] if i else None
            right = spans[i + 1] if i + 1 < len(spans) else None
            if left is None and right is None:
                break
            if left is None:
                target = right
            elif right is None:
                target = left
            else:
                # 合并后两侧同表情可再省一次切换，优先选它。
                target = left if left[2] == right[2] else (left if left[1] - left[0] >= right[1] - right[0] else right)
            target[0] = min(target[0], span[0])
            target[1] = max(target[1], span[1])
            if target is left:
                # 并进左段后重算左段情绪，避免凭空继承。
                target[2] = _dominant(_segment_scores(per_row, target[0], target[1]), target[1] - target[0])
            spans.pop(i)
            changed = True
            break

    # 4) 段数仍然过多时，反复合并"最短且相邻同表情优先"的段落。
    while len(spans) > MAX_SWITCHES:
        best_index, best_size = 0, None
        for i, span in enumerate(spans):
            size = span[1] - span[0]
            if best_size is None or size < best_size:
                best_index, best_size = i, size
        i = best_index
        if i + 1 < len(spans):
            spans[i][1] = spans[i + 1][1]
            spans[i][2] = _dominant(_segment_scores(per_row, spans[i][0], spans[i][1]), spans[i][1] - spans[i][0])
            spans.pop(i + 1)
        elif i > 0:
            spans[i - 1][1] = spans[i][1]
            spans[i - 1][2] = _dominant(_segment_scores(per_row, spans[i - 1][0], spans[i - 1][1]), spans[i - 1][1] - spans[i - 1][0])
            spans.pop(i)

    return [tuple(span) for span in spans]


def suggest(rows, assets):
    """按"段落情绪"给每行分配立绘编号；返回带 bucket / matched / low_confidence 的新列表。"""
    fallback = default_asset(assets)
    if not fallback:
        raise ValueError('请先准备可用立绘')
    bucket_ids = {b: bucket_default_asset(assets, b) or fallback for b in BUCKETS}
    per_row = [_scores(row.get('chinese') or row.get('text') or '') for row in rows]
    spans = segments(rows, per_row)

    out = []
    for low, high, bucket in spans:
        # 段落级判断：没有主导情绪就落回平静/中性立绘，而不是悄悄继承上一段，
        # 否则大段叙事会被前面一句话的情绪整段带走。
        chosen = bucket_ids[bucket] if bucket else bucket_ids['calm']
        assert key_check(chosen)
        for index in range(low, high):
            out.append({**rows[index], 'expression': chosen,
                        'bucket': bucket or 'calm',
                        'matched': 'segment' if bucket else 'neutral',
                        'low_confidence': not bucket})
    return out


def key_check(asset_id):
    """防御性断言：立绘编号必须是字符串（便于早期发现素材配置错误）。"""
    return isinstance(asset_id, str) and bool(asset_id)
