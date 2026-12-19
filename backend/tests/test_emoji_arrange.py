import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from emoji_arrange import EmojiArrange, NO_VISION, _entry_score, endpoint, is_probe, parse_json
from emoji_story import EmojiStory


def make_library(tmp_path, names=('a', 'b', 'c', 'd')):
    root = tmp_path / 'library'
    (root / 'galgame表情包').mkdir(parents=True)
    (root / '不属于galgame的表情包').mkdir()
    for index, name in enumerate(names):
        folder = root / ('galgame表情包' if index % 2 == 0 else '不属于galgame的表情包')
        Image.new('RGBA', (120, 90), (255, 255, 255, 0)).save(folder / f'{name}.png')
    return root


def make_arrange(tmp_path, reply, names=('a', 'b', 'c', 'd'), model=None):
    root = make_library(tmp_path, names)
    story = EmojiStory(tmp_path / 'data', root)
    config = model if model is not None else {'name': '测试模型', 'baseUrl': 'https://example.com/v1',
                                              'model': 'test', 'apiKey': 'secret'}
    assistant = SimpleNamespace(model=lambda: config)
    calls = []

    def chat(config, messages, timeout=90):
        calls.append(messages)
        # 认图前的那次“看图识字”试探，默认回得上来；要看不了图的情况就自己改 arrange.chat。
        if is_probe(messages):
            return '图里写着 OK 123'
        return reply(config, messages, timeout) if callable(reply) else reply

    return EmojiArrange(story, assistant, chat), story, calls


def test_endpoint_allows_http_only_for_private_hosts():
    base = {'model': 'm', 'apiKey': 'k'}
    assert endpoint({**base, 'baseUrl': 'https://example.com/v1'})[0] == 'https://example.com/v1/chat/completions'
    assert endpoint({**base, 'baseUrl': 'https://example.com/v1/chat/completions'})[0].endswith('/chat/completions')
    assert endpoint({**base, 'baseUrl': 'http://100.66.208.55:8000/v1'})[1] is True
    assert endpoint({**base, 'baseUrl': 'http://127.0.0.1:11434/v1'})[1] is True
    with pytest.raises(ValueError):
        endpoint({**base, 'baseUrl': 'http://example.com/v1'})
    with pytest.raises(ValueError):
        endpoint({**base, 'baseUrl': 'https://user:pass@example.com/v1'})
    with pytest.raises(ValueError):
        endpoint({'baseUrl': 'https://example.com/v1', 'apiKey': 'k'})


def test_parse_json_tolerates_fences_and_chatter():
    assert parse_json('```json\n{"picks": []}\n```') == {'picks': []}
    assert parse_json('好的，结果如下：[{"i": 0}] 请查收') == [{'i': 0}]
    with pytest.raises(ValueError):
        parse_json('完全不是 JSON')


def test_status_reports_model_and_learning_progress(tmp_path):
    def reply(config, messages, timeout=90):
        rows = []
        content = messages[1]['content']
        indexes = [part['text'] for part in content if part.get('type') == 'text' and part['text'].startswith('第')]
        return json.dumps([{'i': int(text[1:-2]), 'hasText': index == 0, 'text': '？' if index == 0 else '',
                            'tags': ['问号'], 'desc': '歪头'} for index, text in enumerate(indexes)])
    arrange, story, _ = make_arrange(tmp_path, reply)
    status = arrange.status()
    assert status['configured'] is True and status['total'] == 4 and status['remaining'] == 4
    first = arrange.learn(limit=1)
    assert first['learned'] == 1 and first['remaining'] == 3
    assert story.scan()['textDetection'] == 'ai'
    learned = story.scan()['items'][0]
    assert learned['hasText'] is True and learned['tags'] == ['问号']
    assert story.scan(search='歪头')['total'] == 1 and story.scan(search='问号')['total'] == 1
    assert all(item['hasText'] is None for item in story.scan()['items'][1:])
    assert arrange.status()['textCount'] == 1
    second = arrange.learn()
    assert second['learned'] == 3 and second['remaining'] == 0
    assert arrange.learn()['learned'] == 0


def test_learn_fails_clearly_without_model(tmp_path):
    root = make_library(tmp_path)
    story = EmojiStory(tmp_path / 'data', root)
    assistant = SimpleNamespace(model=lambda: (_ for _ in ()).throw(ValueError('请先配置并选择聊天模型')))
    with pytest.raises(ValueError, match='还没接AI模型'):
        EmojiArrange(story, assistant, lambda *a, **k: '[]').learn()
    assert EmojiArrange(story, assistant).status()['configured'] is False


def test_learn_raises_provider_error_and_keeps_key_out_of_message(tmp_path):
    def reply(config, messages, timeout=90):
        raise ValueError('密钥无效或没有权限，检查 API Key')
    arrange, _, _ = make_arrange(tmp_path, reply)
    with pytest.raises(ValueError) as caught:
        arrange.learn()
    assert 'secret' not in str(caught.value)


def test_learn_sends_images_as_data_urls(tmp_path):
    seen = {}

    def reply(config, messages, timeout=90):
        seen['model'] = config['model']
        seen['images'] = [part for part in messages[1]['content'] if part.get('type') == 'image_url']
        return json.dumps([{'i': index, 'hasText': False, 'text': '', 'tags': [], 'desc': '站着的角色'}
                           for index in range(len(seen['images']))])
    arrange, _, _ = make_arrange(tmp_path, reply)
    arrange.learn()
    assert seen['model'] == 'test' and len(seen['images']) == 4
    assert all(image['image_url']['url'].startswith('data:image/jpeg;base64,') for image in seen['images'])


def test_arrange_picks_by_line_and_reports_text_count(tmp_path):
    arrange, story, calls = make_arrange(tmp_path, 'not json')
    knowledge = {'a': True, 'b': False, 'c': True, 'd': False}
    arrange._save_knowledge({f'galgame表情包/{name}.png' if index % 2 == 0 else f'不属于galgame的表情包/{name}.png': {
        'version': 1, 'hasText': has_text, 'text': '？' if has_text else '',
        'tags': ['疑问'] if has_text else ['大笑'], 'desc': '疑问' if has_text else '笑'}
        for index, (name, has_text) in enumerate(knowledge.items())})

    def reply(config, messages, timeout=90):
        prompt = json.loads(messages[1]['content'])
        seen = [card for card in prompt['表情']]
        calls.append(seen)
        picks = [{'段': line['段'], '编号': next(c['编号'] for c in seen if c['带字'] and c['编号'] % 2 == line['段'] % 2),
                  '理由': ' 台词在发问 '} for line in prompt['要排的段']]
        return '```json\n' + json.dumps({'picks': picks}) + '\n```'
    arrange.chat = reply
    result = arrange.arrange({'units': [{'id': 'u1', 'text': '你在说什么？'}, {'id': 'u2', 'text': '真的假的？'}]})
    ids = [pick['imageId'] for pick in result['picks']]
    assert [pick['id'] for pick in result['picks']] == ['u1', 'u2']
    assert len(set(ids)) == 2 and all(story.resolve(image_id).is_file() for image_id in ids)
    assert result['withText'] == 2 and result['fallback'] == 0 and result['catalog'] == 4
    assert result['picks'][0]['reason'] == '台词在发问'
    # 短名单里不带本地路径，只给编号和画面信息。
    assert all('id' not in card and 'rejected' not in card for card in calls[0])
    assert all(card['类别'] in ('Galgame', '其他角色') for card in calls[0])


def test_arrange_falls_back_locally_for_missing_duplicate_and_excluded_picks(tmp_path):
    arrange, story, _ = make_arrange(tmp_path, 'x')
    arrange._save_knowledge({f'galgame表情包/{name}.png': {'version': 1, 'hasText': True, 'text': '？', 'tags': ['哭'], 'desc': '哭'}
                             for name in ('a', 'c')})
    arrange.chat = lambda config, messages, timeout=90: json.dumps({'picks': [{'段': 1, '编号': 1}, {'段': 2, '编号': 1},
                                                                             {'段': 3, '编号': 2}]})
    result = arrange.arrange({'units': [{'id': 'u1', 'text': '我好难过'},
                                        {'id': 'u2', 'text': '真的吗'},
                                        {'id': 'u3', 'text': '行吧', 'exclude': ['galgame表情包/a.png', 'galgame表情包/c.png']}]})
    # 第2段和第1段选重了，本地补另一张；第3段两张都在排除项里，宁可空着也不硬塞。
    assert [(pick['id'], pick['imageId']) for pick in result['picks']] == [
        ('u1', 'galgame表情包/a.png'), ('u2', 'galgame表情包/c.png')]
    assert result['fallback'] == 1 and result['picks'][1]['reason'] == '按情绪粗配的'


def test_arrange_chunks_large_batches_without_reusing_an_image(tmp_path):
    arrange, _, calls = make_arrange(tmp_path, 'x', names=[f'e{index}' for index in range(24)])
    arrange._save_knowledge({f'{"galgame表情包" if index % 2 == 0 else "不属于galgame的表情包"}/e{index}.png': {
        'version': 1, 'hasText': index % 3 == 0, 'text': '', 'tags': ['笑'], 'desc': '笑'} for index in range(24)})

    def reply(config, messages, timeout=90):
        prompt = json.loads(messages[1]['content'])
        calls.append(len(prompt['要排的段']))
        return json.dumps({'picks': [{'段': line['段'], '编号': prompt['表情'][0]['编号'], '理由': '都选第一张'}
                                     for line in prompt['要排的段']]})
    arrange.chat = reply
    units = [{'id': f'u{index}', 'text': f'第{index}句话'} for index in range(23)]
    result = arrange.arrange({'units': units})
    assert calls and all(size <= 10 for size in calls) and len(calls) == 3
    ids = [pick['imageId'] for pick in result['picks']]
    assert len(ids) == 23 and len(set(ids)) == 23


def test_reject_hides_image_after_two_swaps(tmp_path):
    arrange, story, calls = make_arrange(tmp_path, 'x')
    arrange._save_knowledge({f'galgame表情包/{name}.png': {'version': 1, 'hasText': True, 'text': '', 'tags': ['笑'], 'desc': '笑'}
                             for name in ('a', 'c')})
    pick_first = lambda config, messages, timeout=90: json.dumps({'picks': [{'段': 1, '编号': 1, '理由': '笑'}]})
    arrange.chat = pick_first
    image_id = 'galgame表情包/a.png'
    assert arrange.arrange({'units': [{'id': 'u1', 'text': '好笑'}]})['picks'][0]['imageId'] == image_id
    assert arrange.reject(image_id)['count'] == 1
    # 换掉一次还在候选里，换掉两次就不再选它。
    assert arrange.arrange({'units': [{'id': 'u1', 'text': '好笑'}]})['picks'][0]['imageId'] == image_id
    assert arrange.reject(image_id)['count'] == 2
    assert arrange.arrange({'units': [{'id': 'u1', 'text': '好笑'}]})['picks'][0]['imageId'] == 'galgame表情包/c.png'
    with pytest.raises(ValueError):
        arrange.reject('../secret.png')


def test_arrange_requires_knowledge_and_text(tmp_path):
    arrange, _, _ = make_arrange(tmp_path, '[]')
    with pytest.raises(ValueError, match='还没有文字'):
        arrange.arrange({'units': [{'id': 'u1', 'text': '  '}]})
    with pytest.raises(ValueError, match='先认一遍'):
        arrange.arrange({'units': [{'id': 'u1', 'text': '你好'}]})
    with pytest.raises(ValueError, match='没有要排的段'):
        arrange.arrange({'units': []})


def test_plan_cuts_by_content_and_drops_impossible_cuts(tmp_path):
    arrange, _, _ = make_arrange(tmp_path, 'x')

    def reply(config, messages, timeout=90):
        prompt = json.loads(messages[1]['content'])
        # 只发有两条以上字幕的段，句号从 1 数。
        assert [row['段'] for row in prompt['要分镜的段']] == [1, 2]
        return json.dumps({'cuts': [
            {'段': 1, '切在第几句': 2}, {'段': 1, '切在第几句': 2},
            {'段': 1, '切在第几句': 5}, {'段': 2, '切在第几句': 0},
            {'段': 9, '切在第几句': 1},
        ]})
    arrange.chat = reply
    result = arrange.plan({'rows': [
        {'id': 'a', 'cues': [{'text': '一'}, {'text': '二'}, {'text': '三'}, {'text': '四'}]},
        {'id': 'b', 'cues': [{'text': '只有一句'}]},
        {'id': 'c', 'cues': [{'text': '甲'}, {'text': '乙'}]},
    ]})
    # 重复切点去掉，超出句数的切点丢掉，坏段号丢掉；没切的段不出现。
    assert result == {'cuts': [{'id': 'a', 'after': [2]}], 'rows': 2}


def test_plan_without_model_or_rows_says_so(tmp_path):
    arrange, _, _ = make_arrange(tmp_path, 'x')
    with pytest.raises(ValueError, match='没有要分镜的段'):
        arrange.plan({'rows': []})
    no_model = EmojiArrange(arrange.story, SimpleNamespace(model=lambda: (_ for _ in ()).throw(ValueError('还没接AI模型'))),
                            lambda *a, **k: '{}')
    with pytest.raises(ValueError, match='还没接AI模型'):
        no_model.plan({'rows': [{'id': 'a', 'cues': [{'text': '一'}, {'text': '二'}]}]})
    assert arrange.plan({'rows': [{'id': 'a', 'cues': [{'text': '一'}]}]})['cuts'] == []


def test_routes_are_registered_and_never_return_the_api_key(tmp_path):
    import production_api
    from production_api import ProductionAPI
    from sprite_library import SpriteLibrary

    out_root = tmp_path / 'out'
    out_root.mkdir()
    service = ProductionAPI(tmp_path / 'data', out_root, SpriteLibrary(out_root / 'Sprites'))
    service.emoji_story = EmojiStory(tmp_path / 'data', make_library(tmp_path))
    secret = {'name': '测试模型', 'baseUrl': 'https://example.com/v1', 'model': 'test', 'apiKey': 'top-secret'}
    service.emoji_arrange = EmojiArrange(
        service.emoji_story, SimpleNamespace(model=lambda: secret),
        lambda config, messages, timeout=90: 'OK 123' if is_probe(messages) else json.dumps(
            [{'i': 0, 'hasText': True, 'text': '？', 'tags': ['问号'], 'desc': '歪头'}]))

    class Handler:
        json = None

        def send_json(self, obj):
            self.json = obj

    handler = Handler()
    for action in ('ai-status', 'ai-learn', 'ai-arrange', 'ai-plan', 'ai-reject', 'ai-test'):
        assert '/api/emoji-story/' + action in production_api.POST_PATHS
    assert service.post(handler, '/api/emoji-story/ai-status', {}) is not False
    assert handler.json['configured'] is True and handler.json['total'] == 4
    service.post(handler, '/api/emoji-story/ai-learn', {})
    assert handler.json['learned'] == 1
    service.post(handler, '/api/emoji-story/ai-arrange', {'units': [{'id': 'u1', 'text': '你在看哪里'}]})
    assert [pick['id'] for pick in handler.json['picks']] == ['u1']
    service.post(handler, '/api/emoji-story/ai-reject', {'id': handler.json['picks'][0]['imageId']})
    assert handler.json['count'] == 1
    service.post(handler, '/api/emoji-story/ai-test', {})
    assert handler.json['ok'] is True and handler.json['vision'] is True
    assert all('top-secret' not in json.dumps(vars(handler)[name], ensure_ascii=False)
               for name in vars(handler))


def test_arrange_falls_back_when_model_is_down(tmp_path):
    root = make_library(tmp_path, ('开心-好耶-001', '无语-算了-002', '难过-哭泣-003'))
    story = EmojiStory(tmp_path / 'data', root)
    arrange = EmojiArrange(story, SimpleNamespace(model=lambda: {'model': 'test', 'baseUrl': 'https://example.com/v1'}),
                           lambda config, messages, timeout=90: (_ for _ in ()).throw(ValueError('密钥无效或没有权限，检查 API Key')))
    result = arrange.arrange({'units': [{'id': 'u1', 'text': '算了，无语'}]})
    # 模型整个不通也别让这一页空着，退回按文件名排，并把原因带回去。
    assert result['engine'] == 'local'
    assert result['modelError'] == '密钥无效或没有权限，检查 API Key'
    assert result['picks'][0]['imageId'].endswith('无语-算了-002.png')


def test_probe_reports_whether_model_sees_the_image(tmp_path):
    arrange, _, _ = make_arrange(tmp_path, lambda config, messages, timeout=90: '图里写着 OK 123')
    assert arrange.probe() == {'ok': True, 'vision': True, 'modelName': '测试模型', 'message': '连上了，能看图'}
    arrange.chat = lambda config, messages, timeout=90: '好的，OK，没有图'
    # 客套一句 OK 不算看得见。
    assert arrange.probe()['vision'] is False
    arrange.chat = lambda config, messages, timeout=90: '没有'
    assert arrange.probe()['vision'] is False


def test_name_scheme_gives_text_and_emotion_without_ai(tmp_path):
    root = make_library(tmp_path, ('开心-好耶-001', '无字-抱猫-002', 'sticker_1234'))
    story = EmojiStory(tmp_path / 'data', root)
    page = story.scan(limit=10)
    by_name = {item['name']: item for item in page['items']}
    has_text = by_name['开心-好耶-001']
    assert has_text['hasText'] is True and has_text['text'] == '好耶'
    assert has_text['tags'] == ['开心'] and has_text['emotion'] == '开心'
    no_text = by_name['无字-抱猫-002']
    # 前缀“无字”就是图上没字，正文当画面标签用。
    assert no_text['hasText'] is False and no_text['text'] == ''
    assert no_text['tags'] == ['无字', '抱猫']
    # 旧哈希名认不出来，仍留给 AI 认图（显示名照旧换成“Galgame表情1234”）。
    old = next(item for item in page['items'] if item['id'] == 'galgame表情包/sticker_1234.png')
    assert old['hasText'] is None and old['emotion'] == ''
    assert page['textDetection'] == 'name'
    assert story.scan(search='抱猫')['total'] == 1


def test_arrange_uses_file_names_when_no_model(tmp_path):
    root = make_library(tmp_path, ('开心-好耶-001', '难过-哭泣-002', '无语-算了-003', '无字-抱猫-004'))
    story = EmojiStory(tmp_path / 'data', root)

    def no_model():
        raise ValueError('还没接AI模型')

    def never(config, messages, timeout=90):
        raise AssertionError('没接模型不该发请求')

    arrange = EmojiArrange(story, SimpleNamespace(model=no_model), never)
    status = arrange.status()
    assert status['configured'] is False and status['known'] == 4 and status['remaining'] == 0
    result = arrange.arrange({'units': [{'id': 'u1', 'text': '我今天好开心'},
                                        {'id': 'u2', 'text': '算了，无语'}]})
    picks = {pick['id']: pick['imageId'] for pick in result['picks']}
    assert result['engine'] == 'local' and result['catalog'] == 4
    assert picks['u1'].startswith('galgame表情包/开心') or picks['u1'].startswith('不属于galgame的表情包/开心')
    assert picks['u2'].endswith('无语-算了-003.png')
    # 同一张不重复用。
    assert len(set(picks.values())) == 2


def test_learn_checks_vision_first_and_says_so(tmp_path):
    arrange, story, _ = make_arrange(tmp_path, '[]')
    arrange.chat = lambda config, messages, timeout=90: '没有'
    with pytest.raises(ValueError) as caught:
        arrange.learn()
    assert str(caught.value) == NO_VISION
    assert not story.ai_knowledge()
    # 已经认过一些的库不再试，直接接着认。
    arrange._save_knowledge({'galgame表情包/a.png': {'version': 1, 'hasText': True, 'text': '？', 'tags': [], 'desc': ''}})
    asked = []

    def answer(config, messages, timeout=90):
        asked.append(is_probe(messages))
        return '[]'
    arrange.chat = answer
    assert arrange.learn()['learned'] == 0
    assert asked and not any(asked)


def test_shortlist_reserves_half_the_slots_for_images_with_text(tmp_path, monkeypatch):
    # 无字表情靠标签集体撞字领先时，带字的仍要占一半候选，否则模型看不到它们。
    import emoji_arrange
    monkeypatch.setattr(emoji_arrange, 'SHORTLIST_SIZE', 10)
    arrange, _, _ = make_arrange(tmp_path, '[]', names=[f'e{index}' for index in range(40)])
    knowledge = {}
    for index in range(40):
        folder = 'galgame表情包' if index % 2 == 0 else '不属于galgame的表情包'
        knowledge[f'{folder}/e{index}.png'] = {
            'version': 1, 'hasText': index < 8,
            'text': '真的好难受' if index < 4 else '',
            'tags': ['难受'] if index < 4 else ['哈哈哈哈笑死我了'],
            'desc': '哭' if index < 4 else '笑',
        }
    arrange._save_knowledge(knowledge)
    catalog = arrange._catalog()
    shortlist = arrange._shortlist(catalog, [{'text': '哈哈哈哈笑死我了', 'exclude': []}])
    assert len(shortlist) == 10
    assert sum(1 for entry in shortlist if entry['hasText']) == 5
    # 单个汉字重合不算分：台词里的“笑”不能让只写着“哭”的那张加分。
    terms = {'哈哈', '笑死'}
    cry = next(entry for entry in catalog if entry['hasText'])
    laugh = next(entry for entry in catalog if not entry['hasText'])
    assert _entry_score(terms, laugh) >= 3 and _entry_score(terms, cry) == 0
    assert _entry_score({'难受'}, cry) > _entry_score({'难受'}, laugh)
    # 库不大的时候全部都进候选。
    monkeypatch.setattr(emoji_arrange, 'SHORTLIST_SIZE', 150)
    assert len(arrange._shortlist(catalog, [{'text': '难受', 'exclude': []}])) == 40
