"""节目目录解析：按 EP05 的真实格式造一个最小样本，验解析结果和边界。"""
import wave
from pathlib import Path

import pytest
from forge_import import scan_episode

SCRIPT = """EP05_测试集

================================
第一部分：视频正文（中文剪辑版）
================================

【开场旁白｜EP05_000_旁白.wav】
为什么被妹妹叫杂鱼，反而会开心？

【画面字幕】
ROUND 1!

【天音｜EP05_001_天音.wav】
呐，欧尼，你肯定喜欢被一抹多叫杂鱼吧？

【插入天音的经典游戏语音｜使用游戏原声，不需要重新生成】
杂鱼杂鱼，欧尼你连基本的防御都做不到吗？

【七海｜EP05_002_七海.wav】
等一下！天音，你怎么能这么自然地替欧尼下结论啊？

【画面静止，出现 Galgame 风格选择界面】

▶ 天音说得对
  七海说得对

================================
第二部分：日语 TTS 配音清单
================================

【开场旁白】

EP05_000_旁白.wav
妹に「雑魚」って呼ばれると、どうして嬉しくなるんだろう？

================================
第三部分：天音日语 TTS 清单
================================

EP05_001_天音.wav
ねえ、お兄。妹に「雑魚」って呼ばれるの、絶対好きでしょ？

================================
第四部分：在原七海日语 TTS 清单
================================

EP05_002_七海.wav
ちょっと待って！ 天音、どうしてそんなに自然に、お兄の気持ちを決めつけるの？

================================
第五部分：素材与剪辑注意事项
================================

1. 数字代表播放顺序。
"""


def make_wav(path: Path, seconds: float, rate: int = 8000):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x00\x00' * int(rate * seconds))
    return path


@pytest.fixture
def episode(tmp_path):
    root = tmp_path / 'EP05_测试集'
    material = root / 'Material'
    material.mkdir(parents=True)
    (material / '视频脚本.txt').write_text(SCRIPT, encoding='utf-8')
    (material / '中文字幕.txt').write_text('呐，欧尼\n杂鱼杂鱼\n等一下！\n', encoding='utf-8')
    (material / '日语字幕.txt').write_text('ねえ、お兄\n雑魚雑魚\nちょっと待って！\n', encoding='utf-8')
    (material / '剪映旁白.txt').write_text('为什么被妹妹叫杂鱼，反而会开心？\n', encoding='utf-8')
    make_wav(material / '天音TTS' / 'EP05_001_天音.wav', 2.0)
    make_wav(material / '七海TTS' / 'EP05_002_七海.wav', 1.5)
    return root


def test_scans_episode_into_rows(episode):
    draft = scan_episode(episode)
    assert draft['totals']['rows'] == 6
    assert draft['totals']['lines'] == 2          # 只有两条有配音；旁白缺 wav 不算
    assert [role['name'] for role in draft['roles']] == ['旁白', '天音', '七海']
    assert draft['totals']['cues'] == 3
    assert draft['name'] == 'EP05_测试集'


def test_audio_duration_and_kinds(episode):
    draft = scan_episode(episode)
    kinds = [row['kind'] for row in draft['rows']]
    assert kinds == ['line', 'beat', 'line', 'insert', 'line', 'beat']
    tian = draft['rows'][2]
    assert tian['speaker'] == '天音' and tian['duration'] == pytest.approx(2.0, abs=0.01)
    assert tian['audio'] == 'EP05_001_天音.wav'


def test_japanese_text_is_matched_by_wav_name(episode):
    draft = scan_episode(episode)
    by_audio = {row['audio']: row for row in draft['rows'] if row.get('audio')}
    # 精确相等：以前只断言 startswith，没抓到 _japanese_map 把分隔线、
    # 下一部分标题和注意事项都累加进 ja 的 bug（R7 修掉，见 forge_import）。
    assert by_audio['EP05_001_天音.wav']['ja'] == 'ねえ、お兄。妹に「雑魚」って呼ばれるの、絶対好きでしょ？'
    assert by_audio['EP05_002_七海.wav']['ja'] == 'ちょっと待って！ 天音、どうしてそんなに自然に、お兄の気持ちを決めつけるの？'


def test_timeline_is_cumulative_and_monotonic(episode):
    draft = scan_episode(episode)
    timed = [row for row in draft['rows'] if row.get('start') is not None]
    assert timed[0]['start'] == 0.0
    for before, after in zip(timed, timed[1:]):
        assert after['start'] >= before['end']


def test_missing_audio_is_reported_not_invented(episode):
    draft = scan_episode(episode)
    narration = draft['rows'][0]
    assert narration['speaker'] == '旁白' and narration['duration'] is None
    assert any('EP05_000_旁白.wav' in item for item in draft['warnings'])


def test_beats_are_marked_estimated(episode):
    draft = scan_episode(episode)
    beats = [row for row in draft['rows'] if row['kind'] == 'beat']
    assert len(beats) == 2
    assert all(row['estimated'] for row in beats)
    assert beats[0]['overlay'] == 'ROUND 1!'


def test_subtitles_are_read_in_pairs(episode):
    draft = scan_episode(episode)
    assert draft['subtitle']['zh'] == ['呐，欧尼', '杂鱼杂鱼', '等一下！']
    assert len(draft['subtitle']['ja']) == 3
    assert draft['subtitle']['narration'] == ['为什么被妹妹叫杂鱼，反而会开心？']


def test_subtitle_length_mismatch_warns(episode):
    (episode / 'Material' / '日语字幕.txt').write_text('ねえ、お兄\n', encoding='utf-8')
    draft = scan_episode(episode)
    assert any('行数对不上' in item for item in draft['warnings'])


def test_scan_does_not_touch_source(episode):
    before = {path: path.stat().st_mtime_ns for path in episode.rglob('*') if path.is_file()}
    scan_episode(episode)
    after = {path: path.stat().st_mtime_ns for path in episode.rglob('*') if path.is_file()}
    assert before == after


def test_rejects_folder_without_material_script(tmp_path):
    empty = tmp_path / '随便一个文件夹'
    empty.mkdir()
    with pytest.raises(ValueError, match='视频脚本'):
        scan_episode(empty)


def test_rejects_missing_folder(tmp_path):
    with pytest.raises(ValueError, match='目录不存在'):
        scan_episode(tmp_path / '不存在')


def test_accepts_bare_material_folder(episode):
    """直接把 Material 目录喂进来也应该能解析。"""
    draft = scan_episode(episode / 'Material')
    assert draft['totals']['lines'] == 2
